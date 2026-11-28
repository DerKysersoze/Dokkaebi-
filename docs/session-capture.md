# Session capture — logging every client, honestly scoped

**Status:** P0 (this doc) + P1 + P2 + P3 + P5 fully implemented — all three transcript formats land on the same ingestion core. See [PLAN.md](../PLAN.md) for the v1 design and
[admin-area README](mockups/admin-area/README.md) for the console where Tier-1 data lives.

> Goal: completely log all session work in **any** client — Claude, ChatGPT, local models
> (Ollama / LM Studio / Open WebUI). This document is the honest gap analysis and the phased
> plan to close it. It splits "complete" into two different things because they have different ceilings:

| | Meaning | Achievable? | How |
|---|---|---|---|
| **R1 — everything the agent reported** | Its own words on its work, in structured events | ✅ any MCP/REST client today | Tier-2 job tools (existing) |
| **R2 — what actually happened** | Prompts, replies, side effects in *other* tools/files | ⚠️ only via cooperation, a proxy in the data path, or post-hoc transcript import | Phases P3–P5 below |

A hard limit to accept: no client-side method captures what runs inside a closed cloud sandbox
(ChatGPT's own code execution). Best available there is cooperative reporting + periodic export import.

---

## 1. How sessions are logged today (two tiers)

### Tier 1 — automatic connection recording (zero agent cooperation)

`SessionTracker` middleware in [dokkaebi_mcp/server.py](../dokkaebi_mcp/server.py) intercepts
**every inbound MCP message**:

- `initialize` → one `mcp_sessions` row per *connection* (keyed by the SDK's stable
  `_connection` object), with client name/version, protocol version, transport, best-effort user.
- every `tools/call` → counters (`tool_calls`, `errors`) + `last_activity_at`.
- **P1 (new):** every observed message is also appended to `mcp_session_events` — method, tool
  name, truncated args digest, error flag, duration_ms. This makes Tier 1 a real interaction log,
  not just counters. Observation never breaks the connection: all hooks swallow their own errors.
- long-lived stdio hosts (LM Studio reuses one pipe for all chats) split into fresh rows after an
  idle gap (`session_split_gap_seconds`, admin setting); HTTP sessions are closed by the stale
  reaper; stdio closes at process exit via `atexit`.
- resilience: if the row vanishes under a live connection (admin wipe, DB reset, manual cleanup),
  the next request re-opens a fresh session for that connection — observation keeps landing in a
  visible row instead of silently orphaning (SQLite does not enforce the events FK, and a
  `note_mcp_activity` on a deleted row is a silent no-op).

### Tier 2 — cooperative work logging (the agent must choose to call tools)

Contract (server `INSTRUCTIONS`): `agent_register → job_create → job_log* → job_status →
job_handoff / job_complete / job_fail`. Events are append-only (`events` table, per-job seq,
typed), linked to the session row via `first_job_id`, searchable full-text + semantic.

### Dashboard pipeline

- REST: `GET /api/v1/sessions?limit=N` (board cards) · `GET /api/v1/admin/sessions` (full log) ·
  **P1:** `GET /api/v1/sessions/{id}/calls` (per-connection call log, owner or admin).
- Board renders **chat-session cards** (Proposal A, Nov 2026 — first-class board objects replacing
  the old glance strip, each with an expandable per-session call log); Admin console →
  Connections keeps filters, hide (never delete), and the same call log.

**Consequence to keep in mind:** the dashboard is *guaranteed* to show who connected and how many
reporting calls happened. What it shows about actual work depends on whether the model decided to
call `job_*` tools — and only what the model wrote.

---

## 2. Limitations of MCP-only logging (why "all actions" is not enough)

**Compliance**
1. Reporting is opt-in per model behavior; nothing enforces it. Weak local models skip, forget, or fabricate logs. Quality scales with instruction-following — exactly the variable that differs across clients.
2. MCP only sees calls *to dokkaebi* — never other tools the agent uses (files via another server, shell, web). Tier 1 is a log of reporting, not work.
3. No conversation content: user prompts and model replies never reach dokkaebi unless mirrored into `job_log` (fixable — see P2).

**Coverage & attribution**
4. Client must host MCP: Claude Desktop/Code ✓ · LM Studio Bionic ✓ · Open WebUI ✓ · llama.cpp server ✓ · **Ollama ✗** (not an MCP client; needs ollmcp / Open WebUI / Goose in front) · ChatGPT web/app can add custom MCP plugins (SSE/streaming-HTTP, OAuth or static creds — OpenAI docs).
5. **Fixed by the auth pass:** MCP auth was process-env based (`DOKKAEBI_TOKEN`) and the streamable-HTTP path had no per-request header auth → one identity for all remote HTTP clients today. Now every streamable-HTTP request needs `Authorization: Bearer <token>` (401 + WWW-Authenticate otherwise), sessions are attributed to that user at connect time, and session ownership follows the credential — stdio keeps the env token unchanged.
6. No ground-truth conversation boundary — the unit of observation is *connection*, not chat; idle-gap splitting is a heuristic. **Verified on the Bionic wire log (Nov 2026):** LM Studio reuses ONE stdio pipe across all chats and does NOT re-handshake (`initialize`) when a new chat starts — the new chat's first messages arrive on the already-handshaked connection. So per-chat rows come from the idle-gap split (or stale-row recovery), never from a fresh handshake.

**Fidelity**
7. Tokens/cost are self-reported via `job_status` — unverifiable; local models often don't know their numbers. **Fixed for proxied traffic by P4:** the gateway records exact usage from the upstream's own response and accumulates it on the job counters.
8. Structured `data` fields depend on schema compliance per model.
9. Lifecycle edges: crashed stdio clients can leave rows "live"; the 900s HTTP reaper can split a legitimately idle long task.

**Structural**
10. One-way link only (`session.first_job_id`); no conversation object; multi-job conversations don't represent cleanly.
11. Sync SQLite writes on the hot path — fine for v1, a ceiling once full-fidelity capture is pushed through it.

---

## 3. Client × capability matrix (Nov 2026)

| Client | MCP host? | Cooperative logging (R1) | Full fidelity (R2) |
|---|---|---|---|
| Claude Desktop / Code | ✓ stdio + remote | ✓ via dokkaebi tools | + JSONL transcript import (`~/.claude/projects/…`) — ✅ P5 |
| ChatGPT web/app | ✓ plugin (streaming HTTP/SSE; OAuth or static creds) | ✓ (per-request bearer auth — #5 fixed); model-decided | data-export import — ✅ P5 (the cloud sandbox itself stays closed) |
| OpenAI API workloads | n/a (REST) | ✓ REST is 1:1 with MCP tools | gateway proxy in front of the key — ✅ P4 |
| LM Studio Bionic | ✓ stdio (`mcp.json`) | ✓ (this repo's own test client) | + conversation JSON import — ✅ P5 |
| Ollama / vLLM | ✗ itself; via host | ✓ through any MCP host above | pass-through gateway logging exact usage — ✅ P4 |

---

## 4. Verdict on "an MD file per session"

- **As primary logging mechanism / system of record: no.** It would replace the `events` table
  (append-only, attributed user→agent→job→event, full-text + semantic search) with flat text —
  worse querying/audit semantics, unreliable timestamps, format drift on weak models, write races.
- **As a portable fallback + import source: yes.** It is the only channel that works for clients
  that can write files but can't call tools (ChatGPT-style artifact environments, Aider, plain
  Ollama harnesses), and it matches existing design — `context_snapshots.context_md` already treats
  Markdown as a first-class handoff artifact.
- **Correct shape:** events table stays truth; MD becomes an *exchange format* with a small spec
  (frontmatter: session id, client, model, repo + tagged body lines) and
  an idempotent importer that normalizes MD → jobs/events. That is phase P3 below — implemented,
  with the v1 grammar specified in [md-worklog-format.md](md-worklog-format.md).

---

## 5. Phased plan

| Phase | What | Effort | Status |
|---|---|---|---|
| **P0** | This doc: tiers, limitations, matrix, contract for "complete" | — | ✅ done |
| **P1** | Persist every observed MCP message (`mcp_session_events`) + `GET /sessions/{id}/calls` + admin-console call log view. Zero cooperation needed; kills the "just counters" weakness (#2 partial). | small | ✅ implemented |
| **P2** | Conversation capture: new event type `message` + `job_message(job_id, role, text)` tool (REST parity) mirroring prompts/turns; conversation lane on the job timeline. Works uniformly across Claude / ChatGPT plugin / Bionic / local hosts. | small | ✅ implemented |
| **P3** | MD work-log format spec (`docs/md-worklog-format.md`) + `.dokkaebi/sessions/<id>.md` importer (idempotent, content-hash keyed), dashboard flags `source=imported`. The no-MCP path for file-writing clients. | medium | ✅ implemented |
| **P4** | LLM gateway: pass-through OpenAI-compatible proxy in front of Ollama/vLLM/any endpoint; logs turns + tool payloads + exact `usage` tokens on a job; correlates via `X-DokkaebI-Job`. Only *uncooperative* complete capture for local inference; fixes #7. Contract in [gateway-proxy.md](gateway-proxy.md). | large | ✅ implemented |
| **P5** | Native transcript importers: Claude Code JSONL → jobs/events (full tool calls + results regardless of MCP compliance); LM Studio chat exports; ChatGPT "export data" zip. Reuses P3 ingestion path. Mapping in [transcript-importers.md](transcript-importers.md). | medium-high value | ✅ implemented — all three formats |

The cross-cutting fix that was scheduled for when remote MCP clients get onboarded — **done**: per-request `Authorization: Bearer <token>` auth on the streamable-HTTP transport (limitation #5); stdio keeps `DOKKAEBI_TOKEN` from the environment. See the "Auth implementation notes" below.

### Auth implementation notes (#5)

- **Wiring:** `MCPServer(..., auth=AuthSettings(issuer_url=http://127.0.0.1:<mcp port>, required_scopes=["dokkaebi"]), token_verifier=DokkaebITokenVerifier())` — the SDK installs BearerAuthBackend + AuthContextMiddleware on the streamable-HTTP (and SSE) transports and enforces them on `/mcp`: a missing or invalid `Authorization: Bearer` gets **401 with WWW-Authenticate** before anything runs. The issuer URL is derived from `DOKKAEBI_MCP_HOST:DOKKAEBI_MCP_PORT`, normalizing bind addresses like 0.0.0.0 to loopback.
- **Tokens:** exactly what REST and stdio already accept — a valid workspace token from `POST /api/v1/users`. The verifier returns an AccessToken (client_id = username, subject = user.id, scopes = `["dokkaebi"]`); the SDK then enforces per-principal session ownership across requests — another user's token on your `Mcp-Session-Id` is rejected as "Session not found".
- **Attribution:** handlers read the request identity via the SDK's `get_access_token()` (wrapped by `_per_request_token()`) — tool calls authenticate as that bearer, and SessionTracker attributes the `mcp_sessions` row at `initialize`, replacing the old backfill-on-first-tool-call. stdio has no such context: `DOKKAEBI_TOKEN` from the environment works exactly as before.
- **Rollout:** a running `python -m dokkaebi_mcp http` process picks this up only after restart; HTTP clients must send the header on every request (no session cookies, no state).

### P1 implementation notes

- `mcp_session_events(session_id FK CASCADE, method, tool_name?, args_digest? [≤2048 chars], is_error, duration_ms)` — ordered by autoincrement id; retention follows its parent session row.
- Recorded for every inbound message except `ping`; args digest = truncated JSON of `{method, params}` (secrets may appear here — same redaction-at-read design as event payloads, see the seed "Redaction pass" job).
- Middleware records in a short-lived transaction after the downstream call; all failures swallowed (`_safe_record`), matching the existing observation contract.

### P2 implementation notes

- **Event type `message`** + `data.role ∈ {user, assistant}` on the normal job event stream — so mirrors flow into full-text/semantic search, embeddings, and handoff context for free ("what did the user ask?" becomes answerable).
- **Surfaces:** MCP tool `job_message(job_id, role, text)` · REST `POST /api/v1/jobs/{id}/messages` · listed in the `/api/v1/tools` binding map so non-MCP function-calling clients (OpenAI etc.) get it too. The server `INSTRUCTIONS` teach the contract: mirror the user's prompt when work starts, a short assistant line when you finish or change direction.
- **Conversation ≠ work shape:** mirrors never bump the workflow fingerprint (`_append_event` skips them; `derivePhases` filters them out to keep both sides in agreement), so chatty sessions don't distort board cards. Template digests also skip message turns when picking a headline.
- **Dashboard:** the job detail gets a leading “Conversation · N” phase (stepper + inspector) rendering turns as chat bubbles — user left, assistant right — while work phases keep their existing look.

### P3 implementation notes

- **Format spec v1** in [md-worklog-format.md](md-worklog-format.md): frontmatter `key: value` subset (`client` required; task/repo/branch/project/work_type/status optional) + entries = headings ending in a bracketed tag. `[user]`/`[assistant]` map to the P2 `message` mirrors, so imported conversations render in the same chat-bubble lane as live ones.
- **Deliberate grammar choice:** untagged headings and prose are ignored — only a known `[tag]` creates an entry (unknown tags 400 with the line number). This is what stops common `## Progress` section headers from being misread as events by weak-model files; timestamps stay advisory (best-effort parse, stored as client-claimed `data.worklog_ts`, never ordering — seq is document order).
- **Surfaces:** REST `POST /api/v1/worklogs {content, source_file}` (201 created · 200 resumed) + `scripts/import_worklog.py` CLI for `.dokkaebi/sessions/*.md`. Content-based by design: the server stays stateless and never reads client paths (`source_file` is provenance display only). No MCP tool — this path exists precisely for clients that cannot call tools, so it is outside the `/api/v1/tools` contract.
- **Idempotency:** per-entry content hash over (type, role, text) — timestamp excluded on purpose — stored in `event.data.worklog_entry`; job identity = frontmatter `session_id` or a short hash of the reported file name, kept in `meta.worklog_session`. Unchanged re-import = no-op; appended lines import exactly those events; existing events are never mutated (append-only truth).
- **Lifecycle:** frontmatter `status ∈ active|paused|completed|failed` is applied at import (closed jobs get the same digest/result treatment as live closes); a user-closed job rejects new entries with a 409 — the importer never re-opens work, and continued work starts a fresh session file. Message mirrors keep the P2 fingerprint exclusion for free (same event path).
- **Dashboard:** `_job_view` gains `source: "imported" | "live"`; board cards show an “⤵ imported” chip with provenance in the tooltip.

### P4 implementation notes

- **Pass-through first, logging second:** `POST /v1/chat/completions` forwards to the configured upstream (`DOKKAEBI_GATEWAY_UPSTREAM`, or a per-call `X-DokkaebI-Upstream`) and returns the answer byte-for-byte — JSON round-trips and SSE streams (chunks flow as they arrive; nothing is buffered). Upstream errors pass through with their own status/body and are recorded as an `error` event. Preflight failures are loud before any network traffic: 401 without a valid workspace token, 400 when no upstream is configured.
- **What lands on the job:** request user/assistant turns → P2 `message` mirrors; assistant `tool_calls` (resent history + this response's own) → `tool_call` events with canonical argument payloads in `data.arguments` (bounded at 16 KB); one `progress` line per round-trip carrying exact `usage`; and those numbers **accumulated onto the job counters** (`tokens_in`/`tokens_out`/`cost_usd`) — ground truth for local inference, which is what fixes #7. Streaming reassembles text deltas and tool-call argument fragments by index, and takes `usage` from whichever chunk carries it.
- **Idempotency:** mirrors/tool calls are hashed with the same `worklog.entry_hash` family as P3/P5 (`data.gateway_turn`) — resending conversation history across API calls can never duplicate a mirror, MD-imported mirrors of identical text dedupe too, and legitimate repeats (same tool, different args) both land. The call itself always logs: counters accumulate per real round-trip.
- **Job identity:** `X-DokkaebI-Job` names an existing open job (closed → 409 before proxying; foreign → 403). Without it, calls resume a stable session job keyed by `(upstream host, model)` under agent `llm-gateway`; closed sessions move to the next slot (`#2`, …) instead of being re-opened.
- **Header rules:** dokkaebi auth = `X-DokkaebI-Token` (or an Authorization bearer that is a valid workspace PAT); an upstream API key in `Authorization` passes through untouched unless it was consumed for dokkaebi auth. `X-DokkaebI-*` routing headers never cross to the upstream.
- **Honest limits:** OpenAI chat-completions shape only; `system`/`tool` bodies and non-text content parts are out of v1 scope (same posture as P5's ChatGPT export). The gateway sits in the data path — prompts/payloads/keys are stored verbatim (bounded) under the usual redaction-at-read design. Full contract: [gateway-proxy.md](gateway-proxy.md).

### P5 implementation notes

- **Claude Code JSONL** (`~/.claude/projects/<project-slug>/<session>.jsonl`) lands on the dashboard through the **same ingestion core as the MD work log**: `core/transcripts.py` is a format adapter that produces exactly the same entry stream, so idempotency/identity/lifecycle semantics are identical and the job carries the P3 `source: imported` flag. Built against real 2.x session files; full record→event mapping in [transcript-importers.md](transcript-importers.md).
- **Mapping highlights:** user/assistant text → P2 conversation mirrors (chat-bubble lane, fingerprint-excluded for free); `thinking` blocks skipped on purpose; `tool_use` → `tool_call` with args kept searchable in event data; `tool_result` → `note`, or **`error`** when flagged `is_error` — a failed tool call reads as a blocker on the card; `ai-title` → job task (first user prompt as fallback); `sessionId`/`cwd` basename/`gitBranch`/`message.model` → identity, folder, branch, agent model.
- **Idempotency with legitimate repeats:** entries are salted by record uuid + block ordinal, so the same tool called twice with identical args imports both (hand-written MD logs dedupe repeated lines instead); empty salt keeps P3 hashes byte-identical, so previously imported jobs still re-import as no-ops. Verified live: real session → every timeline entry on first pass, immediate re-run resumed the same job with 0 imported / all skipped.
- **Robustness:** crash-torn JSONL lines are skipped without failing the file; records missing a top-level `type` but carrying `message.role` are recovered from the role instead of silently dropped.
- **Surfaces:** REST `POST /api/v1/transcripts {format, content, source_file}` (201 created · 200 resumed) + `scripts/import_transcript.py` CLI (directory scan is per format: `*.jsonl` / `*.conversation.json`). No MCP tool on purpose — same reasoning as P3: this path is for clients that leave files rather than call tools.
- **LM Studio conversation JSON** (`<epoch-ms>.conversation.json`) is a second registered format on the same core: visible text of the selected version → P2 mirrors; thinking spans / `reasoning_content` skipped; model from `lastUsedModel` (else step `genInfo`); name → task. Defensive by design — LM Studio warns its structure isn't stable, so every field degrades instead of failing; positional salts (`msg-<i>`) keep unchanged and appended chats idempotent. Built against the documented 0.3.x shape + community converters (no local sample existed on this machine).
- **ChatGPT export** (`conversations.json` / shards from the data-export ZIP) is the third registered format on the same core: branch = parent walk from `current_node` (edits/regenerations stay as siblings, out of scope), node ids are salts — a later re-export appends exactly its new turns; REST takes one conversation per call, CLI fans out whole zips including nested part-zips.
- **P5 complete.** Out of v1 scope on purpose: subagent sidechain folders, diffs/snapshots, tool/plugin step capture, attachments/images in ChatGPT exports, and token/usage (→ P4 gateway). Next phase is P4 — the LLM proxy for exact numbers on local inference.
