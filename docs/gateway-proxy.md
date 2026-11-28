# LLM gateway proxy — v1 (P4)

The P4 answer for **local inference with no cooperative logging available** — see
[session-capture.md](session-capture.md) §5. A pass-through OpenAI-compatible proxy in
front of Ollama / vLLM / any endpoint: point the client's `base_url` at Dokkaebi and it
keeps working unchanged, while every call lands on a job with its conversation turns,
tool-call payloads, and **exact** usage tokens.

This is what fixes limitation #7 (self-reported/unverifiable token counts): any traffic
that goes through the gateway has ground-truth numbers — they come from the upstream's
own `usage` field, not from a model reporting about itself.

## Setup

```bash
# .env — where to forward /v1/chat/completions (base URL up to /chat/completions)
DOKKAEBI_GATEWAY_UPSTREAM=http://localhost:11434/v1     # Ollama's OpenAI-compatible endpoint
# DOKKAEBI_GATEWAY_TIMEOUT_SECONDS=600                   # upstream read timeout (default 600)
```

Client side — only `base_url` changes; the key, model and payload keep working:

```python
from openai import OpenAI
client = OpenAI(
    base_url="http://localhost:8100/v1",          # dokkaebi gateway instead of :11434/v1
    api_key="anything",                            # only used if the upstream requires a key — forwarded as-is*
)
# optional, for attribution onto an existing job (see below):
# extra_headers={"X-DokkaebI-Job": "<job_id>"}, "X-DokkaebI-Token": "<dkb_...>"
```

\* see [Header rules](#header-rules). The gateway requires a valid Dokkaebi workspace
token on every call — that is what gives the record an owner.

## Endpoints

| route | behavior |
|---|---|
| `POST /v1/chat/completions` | Forwarded to `<upstream>/chat/completions`. Non-streaming: full JSON round-trip, logged, passed back byte-for-byte. Streaming (`"stream": true`): SSE chunks pass through **as they arrive** (no buffering), and the captured text / tool calls / usage are logged once the stream ends |
| `GET /v1/models` | Upstream catalog passthrough (auth required; no job, no events — a read is not work) |

Errors from the upstream (4xx/5xx bodies, connection failures) pass through with their
original status and body; the call is still recorded as an `error` event on the job.
Dokkaebi's own preflight failures are loud before any network traffic: 401 (no valid
token), 400 (no upstream configured — names `DOKKAEBI_GATEWAY_UPSTREAM`).

## Header rules

| header | meaning | forwarded to upstream? |
|---|---|---|
| `X-DokkaebI-Token` | **Required.** The workspace token that owns the record. Always wins over Authorization for dokkaebi auth | never |
| `Authorization: Bearer …` | If it is a valid Dokkaebi PAT → used for auth (nothing else needed). If not, and X-DokkaebI-Token was used instead → treated as the **upstream's** API key | yes — unless it was consumed for dokkaebi auth |
| `X-DokkaebI-Job` | Log this call on that job (must be yours; closed jobs get 409 before proxying) | never |
| `X-DokkaebI-Upstream` | One-call override of the deployment upstream base URL | never |

## What gets logged, per call

On the resolved job — explicit `X-DokkaebI-Job`, or a stable auto-created inference
session (see [Job identity](#job-identity)):

| source | becomes |
|---|---|
| request `messages` user/assistant text turns | P2 `message` mirrors (`data.role`) — chat-bubble lane, fingerprint-excluded for free. `system` and `tool` roles are context the model sees, not the exchange (v1 scope) |
| assistant `tool_calls` in resent history **and** this response's own calls | one `tool_call` event each; text = `Tool call · <name>`; payload in `data.arguments` (canonical JSON, bounded at 16 KB with a `truncated` flag), plus `data.tool` — searchable like every other tool record |
| the response's assistant text | `message` mirror (`assistant`) |
| one line per round-trip | `progress` event: `LLM call · <model> · N in / M out tokens · <ms>` (or "usage not reported by upstream" when the provider omits it), with exact numbers in `data.prompt_tokens` / `completion_tokens` / `total_tokens` (+ `cost_usd` when present) |
| `usage` object | **accumulated on the job counters** — `tokens_in` += prompt, `tokens_out` += completion, `cost_usd` += reported cost. These are now ground truth for that traffic (#7 fixed) |

Streaming specifics: assistant text is reassembled from delta fragments (trim happens
once at the end), tool-call argument fragments are rejoined by index into one payload,
and `usage` is taken from whichever chunk carries it (OpenAI's final chunk when
`stream_options.include_usage` is set; some providers send it per-chunk — both work).

### Idempotency & repeats

LLM APIs resend the whole conversation on every call, so naive mirroring would
duplicate history into the timeline. Every mirrored turn and tool call carries its
content hash in `data.gateway_turn` (the same `worklog.entry_hash` family as P3/P5):
already-seen entries are skipped, new ones append — exactly like work-log re-imports.
Consequences:

- resending identical history is a no-op for mirrors; the **call itself** still logs
  (each round-trip consumed real tokens → counters accumulate and one progress line lands);
- MD-worklog mirrors of identical text dedupe against gateway mirrors — same hash space;
- legitimate repeats (same tool, different args) both land, because the args are in the hash.

### Job identity

`X-DokkaebI-Job` names an existing job (yours; open — closed jobs 409 before any
network traffic). Without it, calls resume a stable session job keyed by
`(upstream host, model)` (`meta.gateway_session = gw|<host>|<model>`), agent `llm-gateway`,
task taken from the first user prompt. A closed session's identity is never reused —
the next slot (`#2`, …) takes over and old records stay auditable.

## Limits (v1, honest)

- **OpenAI chat-completions shape only.** Ollama/vLLM both expose it; providers with a
  different wire format need an adapter in front (or their own P5-style importer).
- `system`/`tool` message bodies are not mirrored (context noise); tool *calls* and their
  arguments are fully recorded.
- Non-text content parts (images/audio) are skipped, same as P5's ChatGPT export scope.
- The gateway sits **in the data path**: prompts, payloads and API keys are visible here
  and stored verbatim in events (bounded). Same redaction-at-read design as every other
  surface — place it at a trust boundary you control.

## Implementation pointers

| file | role |
|---|---|
| `core/gateway.py` | extraction helpers, header/auth rules, SSE accumulator, client factory (`new_client` is the test seam) |
| `core/service.py` | `gateway_resolve_job`, `gateway_log_call`, `gateway_log_error` — domain logic next to P3/P5 |
| `server/main.py` | `/v1/chat/completions` + `/v1/models` routes (async pass-through, sync DB logging) |
| `core/config.py` | `DOKKAEBI_GATEWAY_UPSTREAM`, `DOKKAEBI_GATEWAY_TIMEOUT_SECONDS` |
| `tests/test_gateway.py` | full pipeline against an in-process mock upstream: auth, forwarding rules, idempotency, streaming, failures |
