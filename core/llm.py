"""Provider-routable LLM calls with a fallback chain.

Order comes from DOKKAEBI_DIGEST_CHAIN (default: openai → anthropic → ollama).
Entries without credentials are skipped. If every provider fails (or none is
configured), callers fall back to the deterministic template digest — the
system always works, including fully offline.
"""

import json
import os
import re
from dataclasses import dataclass
from typing import Optional

import httpx

from . import gateway as gtw
from . import keys
from . import workflows as wf
from .config import settings

SYSTEM_PROMPT = (
    "You are Dokkaebi's digest engine. Summarize an AI agent's work from its event log. "
    'Return ONLY JSON: {"headline": string(<=140 chars, one sentence: what happened and the current state), '
    '"work_type": one of code|debug|research|writing|data|ops|review|support|planning|custom (which kind of work this job is), '
    '"facts": object of at most 6 {snake_case key: one-line value} — the concrete facts that matter for that kind of work '
    "(e.g. root_cause/smoke_call for debug, sources/findings for research, draft/words for writing, runs_ok/runs_failed for ops), "
    '"outcome": string(<=120 chars, the result stated in that work type\'s own terms, e.g. "Root cause: X — fix verified" or "7 sources · 3 findings"), '
    '"done": string[], "in_progress": string[], "next": string[], "risks": string[], "open_questions": string[]}. '
    "Be concrete and use the events' own words where possible."
)


def parse_chain(cfg: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in (cfg or "").split(","):
        part = part.strip()
        if not part:
            continue
        provider, _, model = part.partition(":")
        out.append((provider.strip(), model.strip()))
    return out


def _credentials_ok(provider: str) -> bool:
    # core/keys.py resolves saved (admin-console) keys first, env second —
    # docs/models-keys-plan.md D3. A saved key applies at decision time, no restart.
    if provider in ("openai", "anthropic"):
        return keys.has_key(provider)
    if provider == "ollama":
        return True  # local; the call itself may fail and be skipped
    return False


def _call(provider: str, model: str, user_prompt: str, system: str = SYSTEM_PROMPT, max_tokens: int = 700) -> str:
    timeout = settings.llm_timeout_seconds
    if provider == "anthropic":
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": keys.get_key("anthropic"),
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"]

    if provider == "openai":
        r = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {keys.get_key('openai')}"},
            json={
                "model": model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    if provider == "ollama":
        base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        r = httpx.post(
            f"{base}/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]

    raise ValueError(f"unknown provider: {provider}")


def _parse_json(raw: str) -> Optional[dict]:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def generate_digest(user_prompt: str, chain: Optional[list[tuple[str, str]]] = None) -> tuple[Optional[dict], str]:
    """Walk the fallback chain. Returns (parsed_digest, model_used) or (None, 'template').
    `chain` may be pre-resolved per workspace (user digest pref → deployment
    chain — core/settings.digest_chain_entries); default is the env chain."""
    entries = chain if chain is not None else parse_chain(settings.digest_chain)
    for provider, model in entries:
        if not _credentials_ok(provider):
            continue
        try:
            raw = _call(provider, model, user_prompt)
            digest = _parse_json(raw)
            if digest and str(digest.get("headline", "")).strip():
                for key in ("done", "in_progress", "next", "risks", "open_questions"):
                    if not isinstance(digest.get(key), list):
                        digest[key] = []
                # workflow-aware fields: keep only what is well-formed (the card
                # falls back to deterministic derivation when these are absent)
                if not (isinstance(digest.get("work_type"), str) and digest["work_type"] in wf.WORKFLOWS):
                    digest.pop("work_type", None)
                if isinstance(digest.get("facts"), dict):
                    digest["facts"] = {str(k): str(v)[:120] for k, v in list(digest["facts"].items())[:8]}
                else:
                    digest.pop("facts", None)
                if not (isinstance(digest.get("outcome"), str) and digest["outcome"].strip()):
                    digest.pop("outcome", None)
                return digest, f"{provider}:{model}"
        except Exception:
            continue  # try the next provider in the chain
    return None, "template"


def build_digest_prompt(job, events) -> str:
    lines = [f"TASK: {job.task}", f"STATUS: {job.status}", "EVENTS (oldest→newest):"]
    for e in events[-40:]:
        d = e.data
        ds = ""
        if d:
            try:
                ds = " data=" + json.dumps(d, default=str)[:300]
            except (TypeError, ValueError):
                ds = ""
        lines.append(f"[{e.type}] {e.text}{ds}")
    return "\n".join(lines)


ANSWER_SYSTEM = (
    "You are Dokkaebi's query assistant over an AI agent work log. "
    "Answer the user's question using ONLY the provided evidence. Be concise (<=120 words). "
    "Cite sources inline like (agent·seq). If the evidence is insufficient, say exactly what is missing."
)


def answer_question(user_prompt: str) -> tuple[Optional[str], str]:
    """Walk the same fallback chain; (None, 'template') when no model is reachable."""
    for provider, model in parse_chain(settings.digest_chain):
        if not _credentials_ok(provider):
            continue
        try:
            return _call(provider, model, user_prompt, system=ANSWER_SYSTEM), f"{provider}:{model}"
        except Exception:
            continue
    return None, "template"


def generate_text(user_prompt: str, system: str, max_tokens: int = 700) -> tuple[Optional[str], str]:
    """Custom system prompt + output budget over the same fallback chain
    (Project-Swarm reports — docs/project-swarm.md). (None, 'template') when no
    model is reachable; callers then fall back to a deterministic report."""
    for provider, model in parse_chain(settings.digest_chain):
        if not _credentials_ok(provider):
            continue
        try:
            return _call(provider, model, user_prompt, system=system, max_tokens=max_tokens), f"{provider}:{model}"
        except Exception:
            continue
    return None, "template"


# ============================================================
# Phase 1 — chat provider layer (docs/ai-harness-plan.md §5)
#
# The in-product harness needs what the digest path above doesn't: streaming,
# tool calling, and a per-chat model registry. One adapter family
# (`openai-compatible`) covers LM Studio / Ollama / vLLM / any cloud
# OpenAI-compatible endpoint; `openai` + `anthropic` keep their native paths.
# Keys resolve through core/keys.py — a saved admin-console key wins over the
# env var — entries never carry secrets, so the registry stays browser-safe
# (GET /api/v1/harness/models). Reuses core.gateway's SSE accumulator, usage
# parser and tool-call extraction (no parallel sources).
# ============================================================


class LLMError(Exception):
    """A provider call (or chain walk) failed. The message is user-facing — it
    ends up in a route error detail or smoke output, so it names the fix."""


@dataclass(frozen=True)
class ChatEntry:
    id: str
    label: str
    provider: str  # "openai-compatible" | "openai" | "anthropic"
    model: str
    base_url: str = ""  # openai-compatible only
    key_env: str = ""  # optional env var NAME holding an API key (never the key)
    local: bool = False

    @property
    def required_key_env(self) -> str:
        """The env var NAME holding this entry's API key ("" = keyless)."""
        return self.key_env or {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(self.provider, "")

    def key(self) -> str:
        # Saved key (Admin → Models & digests) wins over env; the entry's
        # key_env NAME stays the env escape hatch (docs/models-keys-plan.md D3).
        return keys.get_key(self.provider, self.required_key_env or None)

    def credentials_ok(self) -> bool:
        if self.provider == "openai-compatible":
            return True  # local endpoints need no key; a dead server is a call failure, not a skip
        return bool(self.key())

    def to_view(self) -> dict:
        """Browser-safe — label/model/provider, never credentials."""
        return {
            "id": self.id,
            "label": self.label,
            "provider": self.provider,
            "model": self.model,
            "local": self.local,
            "base_url": self.base_url,
            "key_required": self.provider in ("openai", "anthropic"),
            "key_configured": bool(self.key()),
        }


def default_chat_models() -> dict[str, ChatEntry]:
    """The approved default provisions (§8): LM Studio first, then the
    OpenAI + Anthropic cloud pair. LM Studio needs no key; the cloud pair is
    skipped in the chain when no key is configured (env OR saved — core/keys.py)."""
    return {
        "lmstudio": ChatEntry(
            "lmstudio", "LM Studio", "openai-compatible",
            settings.lmstudio_model, base_url=settings.lmstudio_url, local=True,
        ),
        "openai": ChatEntry("openai", "OpenAI", "openai", settings.openai_chat_model),
        "anthropic": ChatEntry("anthropic", "Anthropic", "anthropic", settings.anthropic_chat_model),
    }


# JSON-safe snapshot of the defaults — the admin setting's env-default value
# (same import-time pattern as the `digest_chain` default in core/settings.py).
DEFAULT_CHAT_MODELS: dict = {
    k: {
        "label": e.label, "provider": e.provider, "model": e.model,
        "base_url": e.base_url, "key_env": e.key_env, "local": e.local,
    }
    for k, e in default_chat_models().items()
}


def entries_from_dict(raw: dict) -> dict[str, ChatEntry]:
    out: dict[str, ChatEntry] = {}
    for k, e in (raw or {}).items():
        if not isinstance(e, dict):
            continue
        out[str(k)] = ChatEntry(
            id=str(k),
            label=str(e.get("label") or k),
            provider=str(e.get("provider") or ""),
            model=str(e.get("model") or ""),
            base_url=str(e.get("base_url") or "").rstrip("/"),
            key_env=str(e.get("key_env") or ""),
            local=bool(e.get("local")),
        )
    return out


def parse_chain_ids(cfg: str) -> list[str]:
    return [p.strip() for p in (cfg or "").split(",") if p.strip()]


def resolve_chain(pref: str, models: dict[str, ChatEntry], chain_ids: list[str]) -> list[ChatEntry]:
    """`pref` names one entry (the user's chat_pref); empty = the auto chain in
    order. An unknown id raises LLMError — a 400 naming the available entries is
    better than silently answering from a different model."""
    if pref:
        e = models.get(pref)
        if e is None:
            avail = ", ".join(models) or "none"
            raise LLMError(f"unknown model entry '{pref}' — available: {avail}")
        if not e.credentials_ok():
            # a pinned cloud entry without its key: say exactly what is missing
            # (the chain walk would otherwise report the opaque 'no model provisioned')
            need = e.required_key_env or f"{e.provider} API key"
            raise LLMError(
                f"model entry '{pref}' needs an API key — add it under Admin → Models & "
                f"digests → Provider API keys (or set {need} in the environment); "
                "saved keys apply without a restart, or pick 'auto'"
            )
        return [e]
    return [models[i] for i in chain_ids if i in models]


# ---------------------------------------------------------------- wire formats

def _openai_body(model: str, messages: list, tools: Optional[list], max_tokens: int, temperature: Optional[float], stream: bool) -> dict:
    body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": stream}
    if temperature is not None:
        body["temperature"] = temperature
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if stream:
        body["stream_options"] = {"include_usage": True}
    return body


def _tools_anthropic(tools: Optional[list]) -> list[dict]:
    """OpenAI tool shape -> Anthropic shape (name/description/input_schema)."""
    out: list[dict] = []
    for t in tools or []:
        fn = (t or {}).get("function") if isinstance(t, dict) else None
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        out.append({
            "name": fn.get("name"),
            "description": fn.get("description") or "",
            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return out


def _messages_anthropic(messages: list) -> tuple[Optional[str], list[dict]]:
    """OpenAI-shaped messages -> Anthropic (system, messages).

    Handles the full harness history: the assistant's `tool_calls` become
    `tool_use` blocks; `role: "tool"` results become `user` messages with
    `tool_result` blocks (Anthropic has no `tool` role). Consecutive same-role
    messages are merged — Anthropic requires strict user/assistant alternation.
    """
    system_parts: list[str] = []
    out: list[dict] = []
    for i, m in enumerate(messages or []):
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content")
        if role == "system":
            if isinstance(content, str) and content.strip():
                system_parts.append(content)
        elif role == "assistant":
            blocks: list[dict] = []
            if isinstance(content, str) and content.strip():
                blocks.append({"type": "text", "text": content})
            for tc in m.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                name = str(fn.get("name") or "").strip()
                if not name:
                    continue  # unnameable fragment — nothing stable to send
                raw = fn.get("arguments")
                try:
                    inp = json.loads(raw) if isinstance(raw, str) and raw.strip() else {}
                except Exception:
                    inp = {"raw": raw}
                if not isinstance(inp, dict):
                    inp = {"value": inp}
                blocks.append({"type": "tool_use", "id": str(tc.get("id") or f"toolu_h_{i}_{len(blocks)}"), "name": name, "input": inp})
            if blocks:
                if len(blocks) == 1 and blocks[0]["type"] == "text":
                    out.append({"role": "assistant", "content": blocks[0]["text"]})  # plain string when no tool_use (Anthropic accepts both; string is simpler for the text-only case)
                else:
                    out.append({"role": "assistant", "content": blocks})
        elif role == "tool":
            text = content if isinstance(content, str) else (json.dumps(content) if content is not None else "")
            out.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": str(m.get("tool_call_id") or ""), "content": text}]})
        else:  # user (or anything else) -> plain text turn
            text = content if isinstance(content, str) else (json.dumps(content) if content is not None else "")
            out.append({"role": "user", "content": text})
    merged: list[dict] = []
    for msg in out:
        if merged and merged[-1]["role"] == msg["role"]:
            a, b = merged[-1]["content"], msg["content"]
            if isinstance(a, str) and isinstance(b, str):
                merged[-1]["content"] = a + "\n" + b
            else:
                la = a if isinstance(a, list) else [{"type": "text", "text": a}]
                lb = b if isinstance(b, list) else [{"type": "text", "text": b}]
                merged[-1]["content"] = la + lb
        else:
            merged.append({"role": msg["role"], "content": msg["content"]})
    return ("\n\n".join(system_parts) or None, merged)


def _headers(entry: ChatEntry) -> dict:
    h = {"content-type": "application/json"}
    k = entry.key()
    if k:
        h["authorization"] = f"Bearer {k}"
    return h


def _base_for(entry: ChatEntry) -> str:
    if entry.provider == "openai-compatible":
        return entry.base_url.rstrip("/")
    if entry.provider == "openai":
        return "https://api.openai.com/v1"
    raise LLMError(f"unknown provider: {entry.provider}")


# ---------------------------------------------------------------- result parsing

def _parse_openai(rj: dict) -> "ChatResult":
    choices = rj.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    return ChatResult(
        text=gtw.assistant_text(msg),
        tool_calls=gtw.extract_tool_calls(msg),
        usage=gtw.usage_counts(rj.get("usage")),
        finish=str((choices[0].get("finish_reason") if choices else "") or ""),
    )


def _parse_anthropic(rj: dict) -> "ChatResult":
    parts: list[str] = []
    tcs: list[dict] = []
    for block in rj.get("content") or []:
        if not isinstance(block, dict):
            continue
        bt = block.get("type")
        if bt == "text":
            parts.append(block.get("text") or "")
        elif bt == "tool_use":
            tcs.append({"id": block.get("id"), "name": block.get("name"), "arguments": json.dumps(block.get("input") or {})})
    u = rj.get("usage") or {}
    usage = gtw.usage_counts({
        "prompt_tokens": u.get("input_tokens"),
        "completion_tokens": u.get("output_tokens"),
        "total_tokens": (u.get("input_tokens", 0) or 0) + (u.get("output_tokens", 0) or 0),
    })
    return ChatResult(text="".join(parts).strip(), tool_calls=tcs, usage=usage, finish=str(rj.get("stop_reason") or ""))


@dataclass
class ChatResult:
    text: str
    tool_calls: list  # [{"id","name","arguments"}]
    usage: Optional[dict]  # {"prompt","completion","total"[,"cost_usd"]} or None
    finish: str = ""


class AnthropicStream:
    """Feed Anthropic SSE lines; collect text, tool_use blocks (re-assembled
    from input_json_delta fragments by index) and usage."""

    def __init__(self) -> None:
        self._text: list[str] = []
        self._tools: dict[int, dict] = {}
        self.usage: dict = {}
        self.finish = ""

    def feed(self, line: str) -> Optional[str]:
        """Feed one SSE line. Returns the text delta for that line (or None)."""
        line = (line or "").strip()
        if not line.startswith("data:"):
            return None
        payload = line[5:].strip()
        if not payload:
            return None
        try:
            data = json.loads(payload)
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        t = data.get("type")
        if t == "message_start":
            u = (data.get("message") or {}).get("usage") or {}
            self.usage["prompt"] = int(u.get("input_tokens", 0) or 0)
            return None
        if t == "content_block_start":
            cb = data.get("content_block") or {}
            if cb.get("type") == "tool_use":
                self._tools[data.get("index", 0)] = {"id": cb.get("id"), "name": cb.get("name"), "_json": ""}
            return None
        if t == "content_block_delta":
            d = data.get("delta") or {}
            dt = d.get("type")
            if dt == "text_delta":
                txt = d.get("text") or ""
                self._text.append(txt)
                return txt
            if dt == "input_json_delta":
                slot = self._tools.get(data.get("index", 0))
                if slot is not None:
                    slot["_json"] += d.get("partial_json") or ""
            return None
        if t == "message_delta":
            self.finish = (data.get("delta") or {}).get("stop_reason") or self.finish
            u = data.get("usage") or {}
            if u.get("output_tokens") is not None:
                self.usage["completion"] = int(u.get("output_tokens"))
            return None
        return None

    def text(self) -> str:
        return "".join(self._text).strip()

    def tool_calls(self) -> list[dict]:
        out = []
        for idx in sorted(self._tools):
            s = self._tools[idx]
            out.append({"id": s["id"], "name": s["name"], "arguments": s["_json"] or "{}"})
        return out

    def usage_counts(self) -> Optional[dict]:
        p = int(self.usage.get("prompt", 0) or 0)
        c = int(self.usage.get("completion", 0) or 0)
        if p == 0 and c == 0:
            return None
        return {"prompt": p, "completion": c, "total": p + c}


def _line_delta(line: str) -> Optional[str]:
    """The content delta of one OpenAI SSE line (for streaming events)."""
    line = (line or "").strip()
    if not line.startswith("data:"):
        return None
    payload = line[5:].strip()
    if not payload or payload == "[DONE]":
        return None
    try:
        data = json.loads(payload)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    for ch in data.get("choices") or []:
        if not isinstance(ch, dict):
            continue
        src = ch.get("delta") if isinstance(ch.get("delta"), dict) else (ch.get("message") if isinstance(ch.get("message"), dict) else None)
        if not src:
            continue
        c = src.get("content")
        if isinstance(c, str) and c:
            return c
    return None


def _line_finish(line: str) -> Optional[str]:
    line = (line or "").strip()
    if not line.startswith("data:"):
        return None
    payload = line[5:].strip()
    if not payload or payload == "[DONE]":
        return None
    try:
        data = json.loads(payload)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    for ch in data.get("choices") or []:
        if isinstance(ch, dict) and ch.get("finish_reason"):
            return str(ch["finish_reason"])
    return None


# ---------------------------------------------------------------- the calls

async def chat(entry: ChatEntry, messages: list, tools: Optional[list] = None, max_tokens: int = 1024, temperature: Optional[float] = None) -> ChatResult:
    """One non-streaming chat completion on a single entry (any provider).
    Raises LLMError on connection/HTTP failure — the chain walker moves on."""
    if entry.provider == "anthropic":
        system, msgs = _messages_anthropic(messages)
        body: dict = {"model": entry.model, "max_tokens": max_tokens, "messages": msgs}
        if system:
            body["system"] = system
        if temperature is not None:
            body["temperature"] = temperature
        if tools:
            body["tools"] = _tools_anthropic(tools)
        headers = {"x-api-key": entry.key(), "anthropic-version": "2023-06-01", "content-type": "application/json"}
        url = "https://api.anthropic.com/v1/messages"
        client = new_client(settings.harness_timeout_seconds)
        try:
            r = await client.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"{entry.id}: unreachable ({exc.__class__.__name__})") from exc
        finally:
            await client.aclose()
        if r.status_code >= 400:
            raise LLMError(f"{entry.id}: HTTP {r.status_code} — {r.content[:200]!r}")
        return _parse_anthropic(r.json())

    url = _base_for(entry) + "/chat/completions"
    body = _openai_body(entry.model, messages, tools, max_tokens, temperature, stream=False)
    client = new_client(settings.harness_timeout_seconds)
    try:
        r = await client.post(url, json=body, headers=_headers(entry))
    except httpx.HTTPError as exc:
        raise LLMError(f"{entry.id}: unreachable ({exc.__class__.__name__})") from exc
    finally:
        await client.aclose()
    if r.status_code >= 400:
        raise LLMError(f"{entry.id}: HTTP {r.status_code} — {r.content[:200]!r}")
    return _parse_openai(r.json())


async def chat_stream(entry: ChatEntry, messages: list, tools: Optional[list] = None, max_tokens: int = 1024, temperature: Optional[float] = None):
    """Async iterator of streaming events on a single entry:

      {"type":"delta","text"}          — as tokens arrive
      {"type":"tool_calls","calls"}    — reassembled, when the model called tools
      {"type":"usage","prompt",...}    — when the provider reported it
      {"type":"done","finish"}         — always last

    Raises LLMError before the first event when the call can't start."""
    if entry.provider == "anthropic":
        system, msgs = _messages_anthropic(messages)
        body = {"model": entry.model, "max_tokens": max_tokens, "messages": msgs, "stream": True}
        if system:
            body["system"] = system
        if temperature is not None:
            body["temperature"] = temperature
        if tools:
            body["tools"] = _tools_anthropic(tools)
        headers = {"x-api-key": entry.key(), "anthropic-version": "2023-06-01", "content-type": "application/json"}
        url = "https://api.anthropic.com/v1/messages"
        client = new_client(settings.harness_timeout_seconds)
        acc = AnthropicStream()
        try:
            req = client.build_request("POST", url, json=body, headers=headers)
            try:
                resp = await client.send(req, stream=True)
            except httpx.HTTPError as exc:
                raise LLMError(f"{entry.id}: unreachable ({exc.__class__.__name__})") from exc
            if resp.status_code >= 400:
                err = await resp.aread()
                await resp.aclose()
                raise LLMError(f"{entry.id}: HTTP {resp.status_code} — {err[:200]!r}")
            async for line in resp.aiter_lines():
                d = acc.feed(line)
                if d:
                    yield {"type": "delta", "text": d}
            await resp.aclose()
        finally:
            await client.aclose()
        tcs = acc.tool_calls()
        if tcs:
            yield {"type": "tool_calls", "calls": tcs}
        u = acc.usage_counts()
        if u:
            yield {"type": "usage", **u}
        yield {"type": "done", "finish": acc.finish or ("tool_calls" if tcs else "stop")}
        return

    url = _base_for(entry) + "/chat/completions"
    body = _openai_body(entry.model, messages, tools, max_tokens, temperature, stream=True)
    client = new_client(settings.harness_timeout_seconds)
    acc = gtw.StreamAccumulator()
    finish = ""
    try:
        req = client.build_request("POST", url, json=body, headers=_headers(entry))
        try:
            resp = await client.send(req, stream=True)
        except httpx.HTTPError as exc:
            raise LLMError(f"{entry.id}: unreachable ({exc.__class__.__name__})") from exc
        if resp.status_code >= 400:
            err = await resp.aread()
            await resp.aclose()
            raise LLMError(f"{entry.id}: HTTP {resp.status_code} — {err[:200]!r}")
        async for line in resp.aiter_lines():
            acc.feed(line)
            d = _line_delta(line)
            if d:
                yield {"type": "delta", "text": d}
            f = _line_finish(line)
            if f:
                finish = f
        await resp.aclose()
    finally:
        await client.aclose()
    tcs = acc.tool_calls()
    if tcs:
        yield {"type": "tool_calls", "calls": tcs}
    u = gtw.usage_counts(acc.usage)
    if u:
        yield {"type": "usage", **u}
    yield {"type": "done", "finish": finish or ("tool_calls" if tcs else "stop")}


async def chat_auto(entries: list, messages: list, tools: Optional[list] = None, max_tokens: int = 1024, temperature: Optional[float] = None) -> tuple[ChatEntry, ChatResult]:
    """Non-streaming chain walk. Returns (entry_used, result); LLMError when
    nothing is reachable (the message lists each hop's failure)."""
    errors: list[str] = []
    for entry in entries:
        if not entry.credentials_ok():
            continue
        try:
            return entry, await chat(entry, messages, tools=tools, max_tokens=max_tokens, temperature=temperature)
        except LLMError as exc:
            errors.append(str(exc))
            continue
    if errors:
        raise LLMError("no model reachable — " + " | ".join(errors))
    raise LLMError("no model provisioned — set the chat_models registry / env keys (see GET /api/v1/harness/models)")


async def chat_stream_auto(entries: list, messages: list, tools: Optional[list] = None, max_tokens: int = 1024, temperature: Optional[float] = None):
    """Walk the chain, streaming from the first entry that answers. Skips
    entries without credentials; a failure BEFORE the first event falls through
    to the next hop. Once deltas are flowing, a failure is fatal (you can't
    half-stream from one model and continue on another). Yields (entry, event)."""
    errors: list[str] = []
    for entry in entries:
        if not entry.credentials_ok():
            continue
        started = False
        try:
            async for ev in chat_stream(entry, messages, tools=tools, max_tokens=max_tokens, temperature=temperature):
                started = True
                yield entry, ev
            return
        except LLMError as exc:
            if started:
                raise
            errors.append(str(exc))
            continue
    if errors:
        raise LLMError("no model reachable — " + " | ".join(errors))
    raise LLMError("no model provisioned — set the chat_models registry / env keys (see GET /api/v1/harness/models)")


async def list_remote_models(entry: ChatEntry) -> list[str]:
    """The endpoint's model catalog (openai-compatible only — LM Studio / Ollama
    / vLLM expose GET /models). Useful for the setup card and smoke checks."""
    if entry.provider != "openai-compatible":
        raise LLMError(f"model catalog only for openai-compatible entries (got {entry.provider})")
    url = _base_for(entry) + "/models"
    client = new_client(min(settings.harness_timeout_seconds, 15.0))
    try:
        r = await client.get(url, headers=_headers(entry))
    except httpx.HTTPError as exc:
        raise LLMError(f"{entry.id}: unreachable ({exc.__class__.__name__})") from exc
    finally:
        await client.aclose()
    if r.status_code >= 400:
        raise LLMError(f"{entry.id}: HTTP {r.status_code} listing models")
    try:
        data = r.json().get("data") or []
    except Exception:
        return []
    return [str(d.get("id")) for d in data if isinstance(d, dict) and d.get("id")]


def new_client(timeout_seconds: float) -> httpx.AsyncClient:
    """One upstream client per call. Test seam — tests replace this with an
    AsyncClient over httpx.ASGITransport (the core.gateway.new_client pattern,
    tests/test_gateway.py) so the whole path runs against an in-process mock."""
    return httpx.AsyncClient(timeout=httpx.Timeout(float(timeout_seconds), connect=10.0))
