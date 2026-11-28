# Dokkaebi — MCP Guardrails & job_log Fix Plan

**Date:** 2026-11-25 · **Session:** `V27re#zHFDcYp2Ii` · **Job:** `e133fbf5-2035-40f8-9546-781d8fc1d092`
**Status: PLAN — no production files modified. Awaiting approval.**
Companion to `docs/MCP_guardrails-bughunt.txt`.

---

## Part 0 — [PRIORITY] The broken `job_log`: root cause (proven) and fix

### 0.1 What the failing agent actually sent (evidence from the DB)

The server's own audit table (`mcp_session_events`, written by `dokkaebi_mcp/tracker.py`
for **every** inbound MCP message) captured all 10 failed `job_log` calls:

| # | When | Job | `type` sent | Outcome |
|---|------|-----|-------------|---------|
| 251–253 | 2026-11-25 17:28:04–07 | `81c76352…` | **`"work"`** | error ×3 ← **the reported "3 retries"** |
| 104–105 | 2026-11-24 23:53 | `77a98f0c…` | **`"result"`** | error ×2 |
| 233–237 | 2026-11-25 16:32–17:20 | `79362af2…` | `decision`/`progress` (valid) | error ×5 — job was **already `completed`** (finished 15:39:42) |
| 72 | 2026-11-24 18:19 | `bcc1d4f6…` | `note` (valid) | error ×1 — job **`completed`** 18:15:48 |

Failing session: `mcp_sessions.id = 1050b67f…`, client `lmstudio-mcp-server-session` (stdio,
user `bionic`, `tool_calls=15, errors=3`) — an exact match for the bug report.

So there are **two distinct failure modes**, not one broken tool:

1. **Invalid `type`** — the agent invented `"work"` / `"result"`. Allowed set is
   `EVENT_TYPES = ("system","progress","decision","tool_call","artifact","error","handoff","note","message")`
   (`core/common.py:7`). The tool body rejects it at `dokkaebi_mcp/tools/jobs.py:38`.
2. **Logging to a closed job** — 5 calls used valid types but landed after
   `job_complete`/`job_fail`; `core/jobs.py::log_event` raises
   `ServiceError(409, "job is completed")`. This is *intended* contract behavior
   (a job is a closed unit of work) — the agent should have started a follow-up job.

My own probe calls (seq 3/4 in my job) succeed with valid types — confirming the tool
itself is not "consistently broken" for well-formed input.

### 0.2 Why the agent saw *nothing* useful (the real server-side defect)

MCP SDK 2.3.0 (`.venv/Lib/site-packages/mcp/server/mcpserver/tools/base.py`):

- **line 156** — an *anticipated* failure (tool raises `ToolError`) → model sees
  `Error executing tool <name>: <your message>`.
- **line 161** — *any other* exception (a "crash") → model sees **only**
  `Error executing tool <name>`; the original message is withheld and logged server-side.

Our code raises **`RuntimeError`** everywhere an error is expected:

- `dokkaebi_mcp/runtime.py:32` — `except service.ServiceError: raise RuntimeError(...)`
  (affects **every** tool: job-not-found 404, closed-job 409, locked-project 409, …)
- `dokkaebi_mcp/runtime.py:16` — missing token → `RuntimeError`
- `dokkaebi_mcp/tools/jobs.py:38` (job_log `type`), `:49` (job_message `role`),
  `dokkaebi_mcp/tools/context.py:20` (context_search `type`) → `RuntimeError`

`RuntimeError` is not a `ToolError`, so the SDK classifies every one of these as a
crash → the model gets the bare `"Error executing tool job_log"` — **exactly** the
reported error string. The agent could not tell "bad `type`" from "server broken",
retried blindly 3×, then gave up.

### 0.3 Proposed fix (small, surgical, no DB changes)

| # | File | Change |
|---|------|--------|
| A1 | `dokkaebi_mcp/runtime.py` | In `_run`: raise `ToolError(f"[dokkaebi {e.status}] {e.message}")` (import from `mcp.server.mcpserver.exceptions`, verified importable in the pinned SDK) instead of `RuntimeError`; also convert `pydantic.ValidationError` → `ToolError` with a readable one-liner; missing-token `RuntimeError` → `ToolError`. |
| A2 | `dokkaebi_mcp/tools/jobs.py`, `tools/context.py` | Replace the three pre-flight `RuntimeError` type/role checks with `ToolError` (message unchanged: "type must be one of …") — or delete the pre-flight checks entirely and let A1 surface the Pydantic `Literal` validation error. |
| A3 | `dokkaebi_mcp/tools/jobs.py`, `tools/context.py` | Annotate `type`/`role` with `Literal[...]` (the 6 public kinds: `progress | decision | tool_call | artifact | error | note`; `role` = `user | assistant`). The SDK then emits a JSON-schema **`enum`** in `tools/list`, so models see the allowed values *before* guessing. |
| A4 | `core/common.py` (optional) | Keep `EVENT_TYPES` as the internal set; document that MCP exposes the 6 public kinds (server-internal `system/handoff/message` stay server-written). No behavior change. |
| A5 | `tests/` | New tests: (a) `job_log` with `type="work"` returns `is_error=True` **with** the allowed-values text in content; (b) `job_log` on a completed job returns the actionable 409 text; (c) `job_status` with `progress="abc"` keeps the visible schema-validation error. |

**After the fix, the failing agent's call would have returned:**
`[dokkaebi 400] type must be one of progress | decision | tool_call | artifact | error | note`
→ self-correcting in one retry.

**Deliberately NOT proposed (options considered):**
- *Alias mapping* (`work`→`progress`, `result`→`artifact`) — **explained in detail on
  request 2026-11-25**: what an alias does is silently rewrite the agent's value before
  storing it. Concretely, two paths:

  *With no alias (recommended):* the agent's `type="work"` call fails once with a readable
  message (`[dokkaebi 400] type must be one of: progress | decision | tool_call | artifact |
  error | note`), the agent resends with `type="progress"`, and the event is stored under
  the correct, documented type. Cost: one retry. Benefit: the timeline, `context_search`
  type filters, `query_ask` grouping and the skill all stay honest about what each event is.

  *With an alias:* `type="work"` is silently stored as `progress` — the call "succeeds",
  but (a) there is no principled map: is `work` a progress? an artifact? a decision? Every
  mapping is an arbitrary guess baked into code; (b) the next agent invents `info`, `update`
  or `status` and each one needs a mapping decision (whack-a-mole); (c) the contract now has
  6 documented types but quietly accepts N more — docs, skill and REST all drift apart; (d)
  it trains agents to ignore the contract because guessing "kind of works". Since A1
  (readable errors) + A3 (enum in the tool schema, so the model sees the allowed values
  *before* guessing) remove the actual pain, the alias adds complexity and ambiguity for
  no user-visible benefit. Revisit only if field data still shows agents failing on this.
- *Allowing late events on closed jobs*: rejected — closed jobs are an immutable unit of
  work (append-only log principle, PLAN.md §1). The fix is an actionable error message +
  skill guidance ("start a follow-up job"), see Part 3.

**Rollout:** restart the MCP server process (dev: `dok.cmd`/`dokkaebi.bat`); no migration,
no client changes. Existing agents immediately get readable errors.

---

## Part 1 — MCP architecture review: what an agent can send (and what it can't break)

### 1.1 The complete agent-facing surface (14 tools — verified via live `tools/list`)

All writes land in one SQLite/Postgres store; every tool authenticates the caller and
scopes to that user's rows (`_job_for_user` `core/jobs.py:50`, `_agent_for_user`
`core/agents.py:27`, search base query `core/search.py:55` — cross-user access is
structurally impossible on the MCP surface).

| Tool | Agent-controlled inputs | Lands in (table · column) | Guard on typed columns |
|------|------------------------|---------------------------|------------------------|
| `agent_register` | name, provider, model, tags | `agents` (all String/JSON) | name non-empty (`core/agents.py:13`); upsert keyed on (user,name) |
| `job_create` | agent_id, task, repo, branch, base_sha, project, work_type, tags, meta | `jobs` + 1 `events` row + embed queue | agent ownership ✔; `work_type` ∈ 10 values (`core/jobs.py:33`); project reserved-name + delivered-lock check (`core/jobs.py:36-42`); **no max lengths** (gap G1) |
| `job_log` | job_id, type, text, data | `events` (+`jobs.fingerprint`, embed queue) | `type` Literal/allow-list ✔; **text/data unbounded** (gap G1) |
| `job_message` | job_id, role, text | `events` (type=`message`) | role ∈ {user,assistant} ✔; closed-job 409 ✔ |
| `job_status` | status, progress, tokens_in, tokens_out, cost_usd | `jobs` (Integer/BigInteger/Numeric) | **Pydantic `int ge=0, le=100` etc. (`core/schemas.py:184-190`) + MCP JSON-schema `integer` type enforced *before* the tool body runs** → text-into-int is rejected on both transports |
| `job_handoff` | context_md, diff, summary_note | `context_snapshots`, `summaries`, `events`, digest queue | diff truncated at `diff_inline_max` 256KB (`core/jobs.py:173`); **context_md unbounded** (gap G1) |
| `job_complete` / `job_fail` | summary_note, reason, diff | `jobs` close + `summaries` + `events` | diff truncated ✔ |
| `code_propose` | title, diff, base_sha, head_sha | `code_changes` | diff truncated (`core/code_review.py:23`) |
| `code_status`, `job_list`, `context_get`, `context_search`, `query_ask` | filters/queries only | read-only; all scoped to caller (`core/search.py:55`) | ✔ |

Server-side auto-written (never agent-typed): `mcp_sessions.*`, `mcp_session_events.*`
(args digest capped at 2048 chars — `dokkaebi_mcp/tracker.py:28`), `worker_queue.*`,
`summaries.*`.

### 1.2 Verdict on the "rogue agent corrupts the DB" concern

**The specific risk you named (text into boolean/integer columns) is already blocked**,
with proof:

- Typed numeric columns (`jobs.progress`, `tokens_in/out`, `cost_usd`): Pydantic
  `Optional[int] ge=0` (`core/schemas.py:184-190`) on the REST path (422) **and** the MCP
  JSON schema (`integer`) validated by the SDK before the handler runs
  (`.venv/.../tools/base.py:150-160`) → a string can never reach the column.
- `users.is_admin` (Boolean): **no code path** sets it from any request payload —
  only `scripts/seed.py --admin` / direct DB.
- `events.seq`, `context_snapshots.version`, `code_changes.version`: server-computed.
- Enum-like strings (`events.type`, `jobs.status`, `jobs.work_type`): allow-listed
  (Part 0.1/1.1).
- SQL injection: all writes are SQLAlchemy parameterized; the only raw-SQL surface is
  the admin-gated, SELECT-only SQL browser (`server/routers/sql.py`,
  `core/sqlbrowser._assert_select_only`).

**Residual gaps (real, lower severity):**

| Gap | What a rogue agent can do | Proposed fix |
|-----|---------------------------|--------------|
| G1 — unbounded payloads | `job_log` `text`/`data`, `job_create` `meta`/`task`, `job_handoff` `context_md` have **no size limit** → unbounded `events`/`jobs` growth, memory pressure in worker/embeddings, and on Postgres `String(N)` overflows (`repo` 255, `branch` 255, `base_sha` 64, `title` 255 have no `max_length` in the schema) → opaque 500s. SQLite does not enforce column types at all — the app layer is the *only* guard (Postgres would error loudly). | Add `max_length` to schema fields matching the `String(N)` columns; add caps: event `text` ≤ 16 KB, `data` ≤ 64 KB (serialized), `meta` ≤ 16 KB, `tags` ≤ 20×64 chars, `task` ≤ 4 KB, `context_md` ≤ 200 KB, `title` ≤ 255, `repo/branch` ≤ 255, `base_sha` ≤ 64. Return `ToolError`/400 with the cap named. (Numbers are proposals — see open questions.) |
| G2 — no rate limiting / quotas | A misbehaving or malicious agent can flood `events` (each also enqueues embed work) or hammer the LLM gateway via `query_ask`. | Optional per-user rate limit on event-creating tools (e.g., 30 writes/min) + per-job event cap; reuse the settings-registry pattern (`core/settings.py:114-124` already has typed admin knobs) to make limits admin-tunable. |
| G3 — SQLite type affinity | Because SQLite stores out-of-type values silently, a *future* regression that bypasses Pydantic would corrupt silently rather than fail loudly. | Optional CI test: insert a string into `jobs.progress` via the service layer and assert rejection (already passes — pin the behavior). |

**Cap sizes in human terms (asked 2026-11-25 — "how big is that, really?").**
One page of prose ≈ 500 words ≈ 3,000 characters. Real-world maxima currently in the live
DB (175 events, all jobs): `events.text` max **1,383** chars (median 258) · `events.data`
max **1,207** chars (median 95) · `context_md` max **3,211** chars · `task` max **279**
chars · `meta` max **126** chars · `repo` max **13** chars.

| Field | Cap | ≈ characters (ASCII) | ≈ words | ≈ pages of prose | Largest value in the DB today | Headroom over reality |
|---|---|---|---|---|---|---|
| `task` (job_create) | 4,096 B | ~4,000 | ~800 | ~1 page | 279 chars | ~14× |
| event `text` (job_log) | 16,384 B | ~16,000 | ~3,200 | ~4–5 pages | 1,383 chars | ~12× |
| `meta` (job_create) | 16,384 B | ~16,000 | ~3,200 | ~4–5 pages | 126 chars | ~127× |
| `data` (job_log) | 65,536 B | ~65,000 | ~13,000 | ~18–20 pages | 1,207 chars | ~54× |
| `context_md` (job_handoff) | 204,800 B | ~200,000 | ~40,000 | ~55–60 pages | 3,211 chars | ~62× |
| `repo` / `branch` / `title` | 255 B | 255 | — | — | 13 chars | ~19× |
| `base_sha` | 64 B | 64 | — | — | 0 (unused) | full git SHA is 40 chars |
| `tags` | 20 × 64 chars | 1,280 | — | — | 68 chars (2 tags) | ~19× |

Reference points: the existing diff cap is 256 KB ≈ **256,000 chars ≈ 50,000 words ≈ 65+
pages** — so `context_md` at ~200,000 chars is "a bit smaller than a maximum diff", and
a normal handoff `context.md` (the kind the skill writes) runs 2,000–10,000 chars, i.e.
20–100× *below* its cap. A normal `job_log` line is 100–500 chars, i.e. 30–100× below
its cap. In short: **every cap is 12×–127× above the largest value ever logged** — these
limits exist to stop accidents and floods, not to constrain normal work. (Unicode note:
caps are character limits, not bytes — one emoji counts as 1 char, so the char column is
the honest one.)

## Part 2 — Do agent tokens reach user/admin areas? **Yes.**

### 2.1 Proof chain

1. **MCP auth = user auth.** `dokkaebi_mcp/auth.py:44-56` (`DokkaebITokenVerifier.verify_token`)
   calls the same `service.authenticate` as REST and issues
   `AccessToken(subject=user.id)` — an agent session **is** a user session.
   `dokkaebi_mcp/runtime.py:10-21` resolves identity from `DOKKAEBI_TOKEN` (stdio) or the
   per-request bearer (HTTP) — both are user tokens from `POST /api/v1/users` /
   `POST /api/v1/tokens`.
2. **Tokens have no scopes, no expiry, no rotation.** `core/models.py:49-62` — the
   `tokens` table is just (user_id, key_hash, last_used_at). `core/auth_users.py:53-70`
   (`_issue_token`): "Earlier tokens stay valid (test-phase PATs)". The legacy
   `users.key_hash` column is *still* accepted by `authenticate` (`core/auth_users.py:13-24`).
3. **The token is a universal user credential.** `server/deps.py:19-35` (`user_dep`)
   accepts the same tokens on **every** REST route. So an agent holding a token can,
   with HTTP access to :8100:
   - `PUT /api/v1/admin/settings` → deployment-wide settings **if the user is admin**
     (`users.is_admin`, `server/routers/admin.py:86-96`);
   - `GET/POST /api/v1/sql/*` → read the whole multi-tenant DB (admin-gated, SELECT-only);
   - `POST /api/v1/tokens` → **mint unlimited additional user tokens**
     (`server/routers/admin.py:104-110`), no admin gate;
   - `POST /api/v1/users` → create new workspaces (open signup is **on by default**:
     `core/config.py:19` `allow_open_signup: bool = True`);
   - `PUT /api/v1/settings` → the user's own settings (registry-validated,
     `core/settings.py:106-124` — safe).
4. **The MCP surface itself has no admin tools.** All 14 tools are workspace-scoped
   (Part 1.1) — so an admin user's agent cannot do admin *via MCP*. The exposure is:
   (a) REST reuse of the same token, (b) token self-minting, (c) no per-agent revocation —
   killing an agent means killing a user's token, (d) no way to give an agent *less* than
   the user.

### 2.2 Is the Marketo-style proposal redundant? **No — it is not redundant.**

There is currently **no agent-specific credential at all**: one shared user token per
workspace, shared by N agents (attribution is only the self-declared `agent_register`
name, which any client can change per call). The existing `agents` table
(`core/models.py:65-76`) is an *identity/attribution* object — it has no secret, no
scope, no expiry — so it is a good foundation, not a duplicate.

**Proposed design (builds on existing assets; nothing thrown away):**

| Marketo concept | Dokkaebi equivalent | Status |
|---|---|---|
| Service account with permanent AgentID | `agents.id` (already permanent UUID per user+name) | ✔ exists |
| Rotating secret (period X set by admin) | **New** `agent_credentials` table: (agent_id FK, key_hash, scopes JSON, created_at, **rotates_at**, **grace_until**, last_used_at). Rotation period = new admin setting `agent_token_rotation_seconds` (reuse the typed-registry pattern in `core/settings.py`; admin console row) | new |
| Scopes | Default scope set = the 14 MCP tools; agent credentials are **valid on the MCP surface only** — rejected on all REST routes with `403 "agent credentials are MCP-only"`. User tokens keep working as today. | new |
| Rotation mechanics | Admin (or the user who owns the agent) rotates via `POST /api/v1/agents/{id}/credentials` → old secret stays valid until `grace_until` (default 2× the rotation period) so a restart/relace doesn't break in-flight agents; revocation endpoint included. | new |
| Admin visibility | `GET /api/v1/tokens` already lists PATs — extend with per-agent credential rows (name, agent, issued, last_used, grace expiry, rotate/revoke buttons). | extend |

Auth path change (small): `DokkaebITokenVerifier.verify_token` first looks up the hash
in `agent_credentials`; on hit returns `AccessToken(subject="agent:<agent_id>", scopes=[...])`;
`_run` accepts either principal; REST `user_dep` rejects agent-credential hashes.

**Decisions (user, 2026-11-25):**
- **MCP-only confirmed** — agent credentials valid on the MCP surface only; REST rejects them.
- **For now, token issuance lives ONLY in the admin area** — no self-service endpoint yet.
- **Self-service token endpoint (Marketo `client_credentials` model): scoped & documented in
  Part 6, NOT built now.**
- **Interim hardening (old P3) deferred** — "nothing about auth is really built yet and
  dokkaebi is not a live product yet" (user). Revisit at GA: `allow_open_signup=false`,
  per-agent non-admin users.
- **Rate limiting (G2) deferred.**

**Recommendation (revised):** keep the `agent_credentials` design as the auth foundation,
ship it admin-area-only first (issuance/rotation/revocation in the console), and add the
Part 6 endpoint later when self-service is wanted. It is additive and backward-compatible
(user tokens keep working), and reuses three existing mechanisms (agents table,
settings registry, token hashing).

---

## Part 3 — `dokkaebi.md` skill: proposed changes

File: `~/.lmstudio/skills/dokkaebi/SKILL.md` (re-zip `dokkaebi-skill.zip` after editing).
All changes are additive; none conflict with the approved server contract.

1. **Event-type contract (new "Event types" note under Step 3):**
   "`type` must be exactly one of `progress | decision | tool_call | artifact | error | note`.
   Do not invent values (`work`, `result`, `info` are rejected). If unsure, use `note`."
   *(Directly targets the proven failure mode, Part 0.1.)*
2. **Closed-job rule (new line in Step 3 + Step 5):**
   "A completed/failed job is closed — `job_log`/`job_status` on it return 409 by design.
   Never retry on a closed job: file a new job (`job_create`) for follow-up work and
   reference the old job id in its `meta`."
3. **Error-handling guidance (replaces "retry at the next milestone" in Step 3):**
   "If a call returns `Error executing tool <name>` **without** detail, do not blind-retry
   more than once: the error is server-side. Note it (via `job_log` if that tool works,
   otherwise tell the user), continue the real work, and retry once at the next milestone."
4. **Token hygiene (new Step 0.5, one line):**
   "Use only the token provided for this agent. Never reuse a human/admin dashboard token
   for agent work; treat it as a secret and never log or echo it."
5. **Post-approval sync (after Parts 0/2 land):** if the enum (A3) or agent-credential
   flow (Part 2.2) changes anything agent-visible, update the Reference table and the
   `data`-convention line accordingly.

---

## Part 4 — Suggested execution order (after approval)

| Phase | Work | Files touched | Risk |
|-------|------|---------------|------|
| **P1 — job_log fix** | A1–A3 + A5 tests; restart MCP server; re-verify with a repro (invalid type → readable error) | `dokkaebi_mcp/runtime.py`, `dokkaebi_mcp/tools/jobs.py`, `dokkaebi_mcp/tools/context.py`, `tests/` | Low — error-path only; no DB/schema change |
| **P2 — input caps (G1)** | `max_length`/size caps in `core/schemas.py` + service-level guards + tests | `core/schemas.py`, `core/jobs.py`, `core/agents.py` (if needed), `tests/` | Low — adds 400s on oversized input only |
| **P3 — interim token hardening** | ~~`allow_open_signup=false`; per-agent non-admin users~~ **DEFERRED (user 2026-11-25 — not a live product yet)** | — | — |
| **P4 — agent credentials (2.2)** | Migration `0008_agent_credentials`, service + **admin-console-only** issuance/rotation/revocation routes + MCP verifier branch + console UI + tests | `migrations/`, `core/auth_users.py`, `core/service.py`, `server/routers/`, `dokkaebi_mcp/auth.py`, `web/` | Medium — auth path; user tokens unaffected (backward-compatible) |
| **P5 — skill update** | Part 3 edits + re-zip | skill folder, `dokkaebi-skill.zip` | None |
| **P6 — self-service token endpoint** | **Scoped & documented only (Part 6) — NOT scheduled.** Future work: Marketo-style `client_credentials` token minting + `DOKKAEBI_TOKEN` env refresh helper. | (see Part 6) | — |
| — rate limiting (G2) | **DEFERRED (user 2026-11-25)** | — | — |

## Part 5 — Decisions & open items (2026-11-25)

| # | Question | Status |
|---|----------|--------|
| 1 | G1 caps | **Char conversions added above** (Part 1.2) — awaiting your OK on the numbers |
| 2 | Aliases | **Explained in detail** (Part 0.3) — awaiting your call; my rec: no aliases |
| 3 | Agent credential scope | **DECIDED: MCP-only** (REST rejects them) |
| 4 | Token issuance | **DECIDED: admin area only for now**; self-service endpoint **scoped in Part 6, not built** |
| 5 | Interim hardening (P3) | **DEFERRED** — not a live product yet |
| 6 | Rate limits (G2) | **DEFERRED** |
| 7 | Rotation default for `agent_token_rotation_seconds` | still open — I suggest 7 days, grace 14 days, manual (admin console) in v1 |

**Blocked on:** your OK on items 1–2 (or "your recommendations") → then P1 (job_log fix)
is the first implementation step.

---

## Part 6 — Scoped (future, NOT to be built now): self-service agent token endpoint

*Requested 2026-11-25: "scope and document the work that would need to be done to create
a new API endpoint that generates new tokens for an agent" — modeled on Marketo's
`client_credentials` flow, with the response also driving the `DOKKAEBI_TOKEN` env var.*

### 6.1 The model (Marketo `client_credentials`, mapped onto Dokkaebi objects)

Marketo shape (their example):
```
GET <Identity URL>/oauth/token?grant_type=client_credentials
    &client_id=<Client Id>&client_secret=<Client Secret>

→ { "access_token": "cdf01657-…:int",
    "token_type": "bearer",
    "expires_in": 3599,
    "scope": "apis@acmeinc.com" }
```

| Marketo concept | Dokkaebi equivalent | Where it lives |
|---|---|---|
| `client_id` (permanent) | `agents.id` (permanent UUID, already exists) | `agents` table |
| `client_secret` (long-lived, admin-issued) | the agent credential secret (Part 2.2 `agent_credentials.key_hash`) | `agent_credentials` (P4) |
| `access_token` (short-lived, 1 h in their example) | a new **short-lived token row**: hash + `expires_at` + `subject="agent:<agent_id>"` | extend `tokens` (add `subject_type`, `subject_id`, `expires_at`; user PATs = `expires_at NULL`, unchanged) |
| `token_type` | always `"bearer"` | literal in response |
| `expires_in` | seconds until `expires_at` | computed |
| `scope` (Marketo: the owning user of the service) | `"<username>/<agent_name>"` (owning workspace + agent) — the enforced tool-scope set stays server-side | computed |

**Dokkaebi endpoint (proposed contract — deviates from Marketo only in HTTP method):**

```
POST /api/v1/oauth/token                      (JSON body — never the secret in a URL/query
                                              string; URLs land in logs, proxies, browser history)
{
  "grant_type": "client_credentials",
  "client_id":  "<agent_id>",                # = agents.id (permanent, never rotates)
  "client_secret": "<agent credential secret>"   # = the admin-issued agent secret
}

→ 200 {
    "access_token": "dkb_at_<random>",
    "token_type": "bearer",
    "expires_in": 3599,                       # default 1 h, admin-tunable (settings registry)
    "scope": "bionic/bionic-agent"
  }

→ 401 { "error": "invalid_client" }           # wrong/revoked secret — no token, no leak
→ 400 { "error": "unsupported_grant_type" }   # anything but client_credentials
```

Semantics: the **secret rarely changes** (admin rotates it in the console when needed);
the **access token is minted on demand and lives ~1 hour** — so a leaked access token
dies by itself, and a leaked secret is fixed by one admin rotation. This is strictly
better than "rotate one long-lived secret every X days": the rotation pain moves from
*every agent host, every X days* to *one admin action, only when something is wrong*.

### 6.2 The `DOKKAEBI_TOKEN` env-refresh flow (the part you described)

Today `DOKKAEBI_TOKEN` is a static value in the MCP client's env/config (LM Studio MCP
client config, `examples/claude_desktop.json`, shell profile). In this model:

1. **Agent host (or a launcher script) calls `POST /api/v1/oauth/token`** with
   `client_id` + `client_secret` → gets a fresh `access_token` + `expires_in`.
2. **Host writes it into the process environment** — `DOKKAEBI_TOKEN=<access_token>` —
   *before* spawning/connecting the MCP client (stdio: env of the child process; HTTP:
   the `Authorization: Bearer` header value).
3. **Refresh cadence:** at session start, and again whenever `now + margin (e.g. 5 min)
   > expires_at` — i.e., "re-mint when within 5 minutes of expiry". No client-side timer
   needed if the host re-mints at every (re)connection.
4. **Failure path:** 401 → the host surfaces "agent credential revoked/rotated — admin
   must re-issue" (the exact Marketo failure mode: secret rotation invalidates the
   credential, not the token).

Because the secret lives in the *host's* config (admin-managed) and only the
short-lived token touches the wire, the blast radius of any leak is ≤ 1 hour.

### 6.3 Work items to build it (ordered, with rough size)

| # | Item | Files / artifacts | Size |
|---|------|-------------------|------|
| 1 | Migration `0009_token_subjects`: `tokens.subject_type` (`user`\|`agent`, default `user`), `tokens.subject_id` NULL-able (agent_id), `tokens.expires_at` NULL-able (NULL = long-lived user PAT — all existing rows unchanged) | `migrations/versions/0009_*.py`, `core/models.py` | S |
| 2 | Service: `mint_agent_token(db, agent_id, secret, ttl)` — constant-time secret hash check, revoked/expired-secret check, mint + store hash/subject/expiry; `authenticate()` branch: valid unexpired agent token → principal `agent:<id>`; **reject on any REST route** (MCP-only, per decision #3) | `core/service.py`, `core/auth_users.py` | M |
| 3 | Endpoint `POST /api/v1/oauth/token` (contract above) + 401/400 shapes + basic endpoint rate-limit (brute-force the secret) | `server/routers/` (new `oauth.py`), `server/main.py` | S |
| 4 | MCP verifier branch: `DokkaebITokenVerifier.verify_token` resolves agent tokens to `AccessToken(subject="agent:<id>", scopes=[...])`; `_run` accepts agent principals; tools unchanged | `dokkaebi_mcp/auth.py`, `runtime.py` | S |
| 5 | Expiry reaper: existing worker reaper pattern closes expired tokens (or rely on `expires_at` check at auth + nightly purge) | `worker/`, `core/mcp_sessions.py`-style reaper | S |
| 6 | Admin console: per-agent "issue secret / rotate / revoke" + live token list (last used, expiry) | `web/`, `server/routers/admin.py` | M |
| 7 | **Env-refresh helper** (your DOKKAEBI_TOKEN idea): `python -m dokkaebi_cli token --client-id <id>` reads the secret from a local file/env, calls the endpoint, prints `export DOKKAEBI_TOKEN=…` (for shell/profile use) and/or rewrites a designated env file; document the "mint at session start, refresh within 5 min of expiry" pattern in the skill (Part 3 gets a new step) | `dokkaebi_cli.py` (new, small), skill, README | S |
| 8 | Tests: valid mint → MCP call works; expired token rejected; revoked secret → 401; REST call with agent token → 403; user-PAT behavior unchanged (regression) | `tests/` | M |
| 9 | Docs: README "Agent token flow" section + the Marketo-equivalence table (6.1) so operators recognize the model | `README.md`, `docs/` | S |

**Dependencies:** P4 (agent_credentials + admin issuance) must exist first — the
endpoint is just "verify that secret and mint a short-lived token". Total: ~1 day of
focused work (S/M sizes above), zero impact on existing user tokens.

### 6.4 Security notes (baked into the design above)

- Secret **in the JSON body, never in the URL** (Marketo's `GET`+query example leaks
  secrets into access logs/proxies — the one place we deliberately deviate).
- All tokens (long-lived PATs *and* short-lived) stored **sha256-hashed only** — the
  plaintext exists once, at mint time (same as today's `_issue_token`).
- Endpoint rate-limited (it is the only place the secret is tested); 401 responses
  identical for "unknown agent" vs "wrong secret" (no user/agent enumeration).
- `expires_in` enforced server-side at every auth (`expires_at` check) — client never
  decides; reaper is cleanup, not security.
- MCP-only enforcement at the verifier, not just the docs: an agent token presented to
  any REST route → `403 "agent tokens are valid on the MCP surface only"`.
