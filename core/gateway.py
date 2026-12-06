"""P4 LLM gateway (docs/session-capture.md) — pass-through OpenAI-compatible proxy.

Sits in front of Ollama / vLLM / any OpenAI-compatible endpoint and does two things:

1. **Passes traffic through verbatim** — same status code, headers, body
   (JSON or SSE stream) back to the caller. The gateway never rewrites a
   request or response payload; it only adds observability around the call.
2. **Logs every call on a job** — conversation turns as P2 `message` mirrors,
   tool calls with their argument payloads as `tool_call` events, one `progress`
   event per API round-trip carrying the exact `usage` numbers, and those same
   numbers accumulated on the job's token counters. This is ground truth for
   local inference: limitation #7 (self-reported tokens) stops applying to any
   traffic that goes through here.

Identity & idempotency reuse the P3/P5 core:

- turns are hashed with `worklog.entry_hash` — resending conversation history
  across API calls can never duplicate a mirror, and mirrors imported from an
  MD work log dedupe against gateway mirrors of identical text;
- job identity for headerless traffic = `meta.gateway_session`
  (`gw|<upstream-host>|<model>`), so repeated calls resume one job the way a
  re-imported session file does.

Secrets note: the gateway sits IN the data path — prompts, tool arguments and
API keys are visible here and stored in events verbatim (bounded). The same
redaction-at-read design as every other surface applies; place the proxy at a
trust boundary you control.
"""

import json
from typing import Any, Optional

import httpx

# How much of one tool call's argument payload to keep per event (chars).
# Larger payloads get truncated with a flag — events stay queryable and rows
# stay bounded like P1's args digest, but far more complete than it on purpose:
# this IS the work record for uncooperative inference.
GATEWAY_ARGS_LIMIT = 16_384

# Headers that never cross to the upstream (routing/auth are dokkaebi's own).
_NEVER_FORWARD = {
    "host",
    "content-length",
    "connection",
    "transfer-encoding",
    "x-dokkaebI-token",
    "x-dokkaebI-job",
    "x-dokkaebI-upstream",
}


def extract_auth(headers: dict[str, str]) -> tuple[Optional[str], bool]:
    """Resolve the workspace token for a gateway call.

    Order (documented contract): `X-DokkaebI-Token` first — it is dokkaebi's
    own header and always wins; then an `Authorization: Bearer <token>` that
    happens to be a valid workspace PAT. Returns `(token, bearer_consumed)` —
    when the bearer was consumed for dokkaebi auth it must NOT also be forwarded
    to the upstream (it is not their key); otherwise it passes through verbatim."""
    tok = (headers.get("x-dokkaebI-token") or "").strip()
    if tok:
        return tok, False
    authz = headers.get("authorization") or ""
    if authz.lower().startswith("bearer "):
        return authz.split(" ", 1)[1].strip(), True
    return None, False


def forward_headers(headers: dict[str, str], bearer_consumed: bool) -> dict[str, str]:
    """The subset of the incoming headers that may cross to the upstream."""
    out = {}
    for k, v in headers.items():
        lk = k.lower()
        if lk in _NEVER_FORWARD:
            continue
        if lk == "authorization" and bearer_consumed:
            continue
        out[k] = v
    return out


def assistant_text(message: Any) -> str:
    """The visible text of one response `message` object (content may be a string
    or a parts list — images/audio are out of v1 scope)."""
    return _text_of((message or {}).get("content") if isinstance(message, dict) else None)


def upstream_base(headers: dict[str, str], default: str) -> Optional[str]:
    """Per-request `X-DokkaebI-Upstream` wins; else the deployment setting.

    The value is the base URL up to (not including) `/chat/completions`, e.g.
    `http://localhost:11434/v1`. Returns None when neither is configured — the
    route answers 400 with setup guidance instead of guessing a target."""
    raw = (headers.get("x-dokkaebI-upstream") or "").strip() or (default or "").strip()
    if not raw:
        return None
    return raw.rstrip("/")


def _text_of(content: Any) -> str:
    """Message content → plain text. String contents pass through; OpenAI-style
    part lists keep only `type: "text"` parts (images/audio are out of v1 scope,
    like ChatGPT export images in P5)."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            p.get("text")
            for p in content
            if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)
        ]
        return "\n".join(t.strip() for t in parts if t and t.strip()).strip()
    return ""


def extract_turns(messages: Any) -> list[tuple[str, str]]:
    """Conversation mirrors from a request body's `messages` array — user/assistant
    text turns only (system/tool roles are context the model sees, not the exchange;
    v1 scope). Order preserved."""
    out: list[tuple[str, str]] = []
    if not isinstance(messages, list):
        return out
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = (m.get("role") or "").strip()
        if role not in ("user", "assistant"):
            continue
        text_ = _text_of(m.get("content"))
        if text_:
            out.append((role, text_))
    return out


def canonical_args(arguments: Any) -> str:
    """Stable canonical form of a tool-call argument payload — dicts/lists via
    sorted-key JSON; JSON strings re-serialized the same way so `{"a":1}` and
    `'{"a": 1}'` hash identically (resends must dedupe)."""
    if arguments is None:
        return ""
    if isinstance(arguments, (dict, list)):
        try:
            return json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        except Exception:
            return str(arguments)
    s = str(arguments).strip()
    if not s:
        return ""
    if s[0] in "{[":
        try:
            return json.dumps(json.loads(s), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        except Exception:
            return s
    return s


def extract_tool_calls(message: Any) -> list[dict]:
    """Complete `tool_calls` from a message object (request history or the
    response choice). Fragments are handled by StreamAccumulator instead."""
    tcs = message.get("tool_calls") if isinstance(message, dict) else None
    out = []
    for tc in tcs or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "").strip()
        args_raw = fn.get("arguments")
        if not name and (args_raw is None or str(args_raw).strip() == ""):
            continue  # empty fragment — nothing to record
        out.append({"id": tc.get("id"), "name": name, "arguments": args_raw})
    return out


def usage_counts(usage: Any) -> Optional[dict]:
    """Exact token numbers from a response's `usage` object (OpenAI shape; Ollama /
    vLLM emit the same fields). None when absent or all-zero — some providers
    omit it, and we log 'not reported' instead of guessing."""
    if not isinstance(usage, dict):
        return None

    def _i(v: Any) -> int:
        try:
            n = int(v)
            return n if n >= 0 else 0
        except (TypeError, ValueError):
            return 0

    prompt = _i(usage.get("prompt_tokens"))
    completion = _i(usage.get("completion_tokens"))
    cost_raw = usage.get("cost")
    cost = float(cost_raw) if isinstance(cost_raw, (int, float)) and not isinstance(cost_raw, bool) else None
    if prompt == 0 and completion == 0 and cost is None:
        return None
    total = _i(usage.get("total_tokens")) or (prompt + completion)
    out = {"prompt": prompt, "completion": completion, "total": total}
    if cost is not None:
        out["cost_usd"] = cost
    return out


class StreamAccumulator:
    """Feed SSE lines from a streamed chat-completion response and collect the
    loggable shape: assistant text (delta fragments concatenated), tool calls
    reassembled by index, and `usage` (OpenAI sends it in a final chunk when
    `stream_options.include_usage` is set; some providers send it per-chunk)."""

    def __init__(self) -> None:
        self._text_parts: list[str] = []
        self._calls: dict[int, dict] = {}
        self.usage: Optional[dict] = None

    def feed(self, line: str) -> None:
        line = (line or "").strip()
        if not line.startswith("data:"):
            return  # event:/id:/comments — protocol noise
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            return
        try:
            data = json.loads(payload)
        except Exception:
            return  # non-JSON SSE from a quirky provider — pass-through keeps working, we just log less
        if not isinstance(data, dict):
            return
        usage = data.get("usage")
        if isinstance(usage, dict):
            self.usage = usage
        for ch in data.get("choices") or []:
            if not isinstance(ch, dict):
                continue
            delta = ch.get("delta") if isinstance(ch.get("delta"), dict) else None
            full = ch.get("message") if isinstance(ch.get("message"), dict) else None  # non-delta shape
            src = delta if isinstance(delta, dict) else full
            if not isinstance(src, dict):
                continue  # empty-delta / keepalive chunk (LM Studio sends "delta": {}) — nothing to record
            content = src.get("content")
            if isinstance(content, str) and content:
                # Deltas are exact string fragments — keep them raw (a trailing space is part of the text);
                # trimming happens once in .text(). Parts lists (rare mid-stream) fall through to _text_of.
                self._text_parts.append(content)
            else:
                text_ = _text_of(content)
                if text_:
                    self._text_parts.append(text_)
            for i, tc in enumerate(src.get("tool_calls") or []):
                if not isinstance(tc, dict):
                    continue
                slot = self._calls.setdefault(i, {"id": None, "name": "", "args": ""})
                if isinstance(tc.get("id"), str) and tc["id"]:
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if isinstance(fn.get("name"), str):
                    slot["name"] += fn["name"]  # names usually arrive whole; += is safe for splits too
                args_part = fn.get("arguments")
                if isinstance(args_part, str):
                    slot["args"] += args_part

    def text(self) -> str:
        return "".join(self._text_parts).strip()

    def tool_calls(self) -> list[dict]:
        out = []
        for i in sorted(self._calls):
            name = self._calls[i]["name"].strip()
            args_raw = self._calls[i]["args"]
            if not name and args_raw == "":
                continue
            out.append({"id": self._calls[i].get("id"), "name": name, "arguments": args_raw})
        return out


def new_client(timeout_seconds: float) -> httpx.AsyncClient:
    """One upstream client per proxied request. Test seam: tests replace this
    with a factory returning an AsyncClient over `httpx.ASGITransport` so the
    whole proxy runs against an in-process mock upstream (tests/test_gateway.py)."""
    return httpx.AsyncClient(timeout=httpx.Timeout(float(timeout_seconds), connect=10.0))


def truncate_args(canonical: str) -> tuple[str, bool]:
    """Bound one event's argument payload (see GATEWAY_ARGS_LIMIT)."""
    if len(canonical) <= GATEWAY_ARGS_LIMIT:
        return canonical, False
    return canonical[:GATEWAY_ARGS_LIMIT] + f"… [truncated at {GATEWAY_ARGS_LIMIT} chars]", True
