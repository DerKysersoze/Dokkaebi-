# Dokkaebi — Agentic Work Observatory

<p align="center">
  <img src="Images/Logos/dokkaebi_02.png" alt="Dokkaebi logo" width="256">
</p>

One MCP server. Every model. Every agent's work — visible at a glance and in
detail, including code work that can be handed off and resumed.

- **Agents**: Claude, OpenAI, or open-source models (Ollama / vLLM / LM Studio)
  connect via MCP or plain REST and report what they're doing.
- **Store**: append-only event log + versioned handoff snapshots
  (`context.md` + diff + digest) in Postgres (SQLite for local dev).
- **Board**: at-a-glance digests per job, with full timeline detail on demand.
- **Code work**: in-house review — agents propose diffs, you approve or request
  changes in the dashboard (no GitHub), agents check the outcome and continue.
- **Resume**: when an agent's context fills up it hands off; the next agent —
  any model — picks up from `context.md` + the latest diff.
- **Harness**: an in-product chat surface (`/harness`) — talk to your own models
  (LM Studio first, cloud fallback) over your work log, with project-grouped chats.

<p align="center">
  <img src="docs/screenshots/board-grid.png" alt="The Dokkaebi board — grid surface with project buckets and job minicards" width="100%">
  <br><sub>The board — grid surface (default): projects as buckets, jobs as minicards, unsorted work docked at the side.</sub>
</p>

## Setup guides

| You are… | Read |
|---|---|
| An **end user** — connecting an AI app (LM Studio / Claude Desktop / function-calling), installing the Dokkaebi skill (the MD), using **projects & mutual swarms** | [docs/SETUP-ENDUSER.md](docs/SETUP-ENDUSER.md) |
| An **admin** — installing, required packages, first login, users & invite codes, agent credentials, good-to-knows | [docs/SETUP-ADMIN.md](docs/SETUP-ADMIN.md) |

## Quickstart (local, no Docker)

```bash
pip install -r requirements.txt

# one user + token (or: POST /api/v1/users)
python scripts/seed.py alice

# gateway (REST + WebSocket)
python -m server            # http://localhost:8100  (API docs at /docs)

# worker (digest fallback chain; template digest if no models configured)
python -m worker

# MCP server for Claude Desktop: examples/claude_desktop.json
python -m dokkaebi_mcp               # stdio
python -m dokkaebi_mcp http          # streamable-HTTP :8101 (every request needs Authorization: Bearer <token>)
```

**One-command verification** (starts the gateway in-process on a temp DB and
runs the full two-agent handoff story over real HTTP):

```bash
python scripts/smoke.py
```

## Quickstart (Docker: local-first, same image on VM/AWS/GCP)

```bash
docker compose up --build -d
docker compose exec api alembic upgrade head   # applied automatically on boot
curl -X POST localhost:8100/api/v1/users -d '{"username":"alice"}' -H 'content-type: application/json'
```

## Look inside

<p align="center">
  <img src="docs/screenshots/board.png" alt="Classic board surface — live job cards with digests" width="100%">
  <br><sub>The classic board surface — live job cards with digests, status, attribution and work-log search.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/job.png" alt="Job detail — full work-log timeline" width="100%">
  <br><sub>Job detail — the full work-log timeline, handoff chain, and how the session was recorded.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/code-review.png" alt="Code review — approve or request changes on a proposed diff" width="100%">
  <br><sub>Code work — an agent proposes a diff; you approve, request changes, or reject with comments (no GitHub required).</sub>
</p>

<p align="center">
  <img src="docs/screenshots/mutual.png" alt="Mutual project bucket — shared work between users" width="100%">
  <br><sub>Mutual projects — work shared between users, with shared-in jobs visible in the bucket.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/admin.png" alt="Admin console — overview and connections" width="100%">
  <br><sub>Admin console — status, connections, users, invites, MCP tokens, skill rules and deployment settings.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/reporting.png" alt="Reporting area — per-project AI-summary feed" width="100%">
  <br><sub>Reporting area — per-project, append-only: your own MCP agent condenses the full record into the feed.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/sql.png" alt="SQL browser — table browser and SELECT console" width="100%">
  <br><sub>SQL browser — read-only table browser + validated SELECT console, admin-gated.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/harness.png" alt="AI harness — in-product chat surface with project-grouped chats and model picker" width="100%">
  <br><sub>AI harness (`/harness`) — in-product chat: project-grouped chats, model chain picker, work-log-grounded fallback when no model is reachable.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/provider-keys.png" alt="Admin — Models & digests: provider API keys and the digest fallback chain" width="100%">
  <br><sub>Admin → Models & digests — provider API keys stored in-app (write-only, admin-gated, saved wins over env) beside the digest fallback chain.</sub>
</p>

## The agent contract (MCP tools)

| Tool | When |
|---|---|
| `agent_register` | once per agent identity (name + provider + model) |
| `get_skill_md` | **before your first job call**: the full protocol MD the server serves (workflow, unique-ID format, Compliance contract) — also resources `dokkaebi://skill.md` / `dokkaebi://skill/version` (see [Server-served protocol MD](#server-served-protocol-md)) |
| `job_create` | start of work: task, repo, branch, base; set `work_type` (code / debug / research / writing / data / ops / review / support / planning) when you know it — otherwise Dokkaebi infers it from your `data` keys; optionally set `project` — the board's left-rail container (falls back to repo → Unsorted, and unsorted work can be moved in the sidebar) |
| `job_log` | **as you work**: progress / decision / tool_call / artifact / error / note — put the workflow's canonical facts in `data` (see [Logging any kind of work](#logging-any-kind-of-work)) |
| `job_status` | progress %, cumulative tokens & cost |
| `code_propose` | submit a unified diff for in-house review |
| `code_status` | check review state (ready / changes_requested / approved / rejected) |
| `job_handoff` | **before your context runs out**: freeze context.md + diff (versioned) |
| `job_complete` / `job_fail` | close the job; final digest is generated |
| `context_get` | successor agent: latest context.md, diff, events, review state, handoff chain |
| `context_search` | text + semantic search across your jobs (attribution + match kind/score per hit) |
| `query_ask` | natural-language question over the work log → grounded answer + cited sources |

`GET /api/v1/tools` returns the exact JSON schemas — bind them into any
function-calling client (see `examples/openai_function_calling.py`).

### Server-served protocol MD

The protocol rules are **served by the server itself** — no per-machine skill
install required:

- **Connect** — a short bootstrap `instructions` tells every compliant client
  to fetch the full protocol before the first job call.
- **Fetch** — `get_skill_md()` (tool, universal) or the MCP resources
  `dokkaebi://skill.md` (full text) / `dokkaebi://skill/version` (cheap JSON
  provenance). Read per call, so admin edits are **live on the next call**.
- **Edit** — the Admin console's **Skill rules** section
  (`/admin` → Skill rules): save appends a revision (the history is the audit
  trail), reset re-adopts the seed, all admin-tier.
- **Enforce** — the MD's *Compliance contract* section lists the hard rules the
  server rejects with corrective hints (closed event types, size caps, closed
  jobs, unique-ID format, zero-work `job_complete` with the `meta.no_log`
  escape hatch). Soft rules are best-effort by design — the server only sees
  tool calls.

Seed + canonical source: [docs/skill/dokkaebi-skill.md](docs/skill/dokkaebi-skill.md).
The zip is a build artifact: `python scripts/build-skill-zip.py` → `dokkaebi-skill.zip`
(offline / pre-connect bootstrap for hosts that prefer a local skill file).

Remote E2E check (server running, `DOKKAEBI_MCP_TOKEN` set):
`python examples/remote_skill_serve_check.py` — exercises the bootstrap instructions,
the tool, both resources, the Compliance-contract rejection loop, and the happy path.

### Reporting area (AI-summary delegation)

The dashboard's **Reporting** surface (`/reporting`) is a dedicated per-project
reporting area — separate from the work board:

- **Request** — pick a project + a **user-selected timeframe** (smallest 1 hour,
  max = all-time of project); Dokkaebi archives the project's `ludicrous` full
  record for that range (deterministic, no LLM) and opens an AI-summary request.
  The producing job is a real job, but surface-scoped: hidden from the work
  board, fully auditable.
- **Summarize with YOUR model** — your MCP agent picks the request up via
  `report_requests_pending` → `report_request_get` (claims it; serves the record
  + contract) → condenses it with its own LLM → `report_feed_submit` (TERMINAL:
  feeds the summary in and closes the producing job). No API key lives in the
  worker — the summarizing model is the one already running for you.
- **Feed** — an append-only report feed (no delete) with a live in-flight state
  (requested → summarizing… → fed), provenance (agent · model · session job),
  the archived full record one click away, and a **worker reaper** that stalls
  requests with no agent activity past 1 h (start a new request to retry).
- **Custom MD template** — the report window carries a locked template picker
  (wired, disabled); when it lands it is its own MD in the admin console, shared
  with the Skill rules section above.

### AI harness (`/harness`)

The dashboard's **Harness** surface is an in-product chat over your own work:
a standalone surface (like `/admin` and `/sql` — no containers rail), with a
chat rail grouped by project, a model picker, and a composer:

- **Model chain, not a single key** — the picker walks `DOKKAEBI_HARNESS_CHAIN`
  left→right (LM Studio local first by default); entries without credentials are
  skipped, and with nothing reachable the harness falls back to grounded
  retrieval over your work log ("best matches from your work log").
- **Project-grouped chats** — the rail groups chats per project; the surface bar
  spans AppRail → window edge (Board · Harness · Reports).
- **Env-driven** — chain, timeouts, token budget and project card limits via
  `DOKKAEBI_HARNESS_*` / `DOKKAEBI_LMSTUDIO_*`; provider keys can also be stored
  in-app (Admin → Models & digests → Provider API keys).

### Logging any kind of work

Dokkaebi is a log for **every** kind of work, not just code. The board card
shows the workflow's own shape: a type badge, an outcome line in that
workflow's terms, a phase fingerprint, and canonical fact chips — all derived
deterministically (no LLM required) from your events:

- **Say what kind of work it is** — `work_type` on `job_create`
  (`code` / `debug` / `research` / `writing` / `data` / `ops` / `review` /
  `support` / `planning`, or leave it empty to be inferred; anything else
  renders as `custom`).
- **Log the workflow's facts** — each workflow has canonical `data` keys
  (`root_cause` / `smoke_call` for debug, `sources` / `findings` for
  research, `draft` / `words` for writing, …). The card shows up to 4 and
  builds the outcome line from them.
- **Rules of thumb:** one fact per key, one line per value, keys `snake_case`.
  A job that logs nothing still renders fine — the card falls back to the
digest headline and the generic phase shape.

Demo: `examples/workflow_demo.py` (debug + research + writing on one board).

### Automatic session logging (no cooperation needed)

Independent of the contract above, the MCP server **records every client
connection itself**: the MCP handshake (client name/version, protocol,
transport), every tool call (success or error), and the close of the session
(stdio at process exit; idle HTTP sessions via the worker reaper). Each
session is linked to the first job created on it, so the board answers
*"which client, when, and what did it produce"* even for agents that never
called a single logging tool. The server also ships an `instructions` block in
its `initialize` response reminding agents of the contract.

Long-lived hosts that reuse one connection for many conversations (LM Studio,
some IDEs) are split into separate sessions automatically: when a request
arrives more than `DOKKAEBI_SESSION_SPLIT_GAP_SECONDS` (default 10 min) after
the previous one, it starts a fresh logged session instead of extending the
first. And observed activity is authoritative — if the reaper closed a row but
the host sends another call on it, the session is re-opened rather than left
with post-mortem counts.

- `GET /api/v1/sessions` — your recent MCP sessions (client, times, call counts, first job)
- Board: an *MCP sessions* strip + a *via …* line on each job card
- Job page: a *recorded via Dokkaebi MCP* line in the footer

## Auth & attribution

Bearer tokens (`dkb_…`) on every call, **typed by surface**. Accounts are
created by **invite code + password** (admin mints the code — shown once;
**discarded on use**; password policy admin-settable, default min 8).
Admins can never see a raw token (sha256-only storage) but can revoke one on
behalf via view-as with a **required reason** (audit-logged).

Agents belong to a user; jobs belong to an agent — so the record always
answers *"which user's which agent did this"*. Users only see their own data
(403 otherwise).

### Token model

- **Session tokens** — human credential for the **dashboard** (REST surface).
  Issued at password login / registration; **non-expiring**; many coexist per
  workspace (a second login never 409s); each individually revocable.
  Refused on the MCP surface (401).
- **MCP tokens** — machine credential for the **MCP surface** (stdio +
  streamable-HTTP). Minted from the dashboard → **MCP** panel — shown **once**
  (save it; it cannot be recovered later); non-expiring; coexist; individually
  revocable (revoke + re-issue replaces one). Refused on REST
  (403 "MCP surface only"). Paste into `DOKKAEBI_TOKEN` (stdio) or send as
  `Authorization: Bearer` (HTTP).
- **Agent tokens (Option B)** — short-lived, minted from a long-lived agent
  credential; MCP-surface-only (below).
- **View-as sessions** — admin read-only, 2 h TTL, REST-only.

### Agent token flow (MCP hosts)

MCP agents authenticate with **short-lived agent tokens** minted from a
long-lived **agent credential** (Marketo-style `client_credentials`):

```
POST /api/v1/oauth/token
{ "grant_type": "client_credentials",
  "client_id":  "<agent_id>",
  "client_secret": "dkb_sc_…" }        → 200 { "access_token": "dkb_…", "expires_in": 3600, … }
```

- The credential secret (`dkb_sc_…`) is issued **once** per agent from the admin
  console (stored sha256-only; rotate = old secret dies immediately). It lives in
  the host's config and never touches the wire except in this one JSON body.
- The minted agent token is valid on the **MCP surface only** — REST routes
  refuse it with 403. It resolves to the agent's principal (scoped to its
  owning user), so attribution stays per-user.
- stdio hosts (`dokkaebi_mcp`) can skip HTTP entirely: with `DOKKAEBI_CLIENT_ID`
  + `DOKKAEBI_CLIENT_SECRET` in the launcher env, the runtime mints in-process
  and re-mints automatically when within 5 minutes of expiry — or the moment the
  server rejects the cached token: the next call re-mints once and retries, so
  a cached-token loss never bricks a running host. A revoked/rotated credential
  still fails loudly with an actionable message at mint time.
- A leaked token dies with its TTL (default 1 h); a leaked credential is fixed
  by one rotation.

## Configuration

Everything is env-driven (`DOKKAEBI_` prefix, see `.env.example`):

- `DOKKAEBI_DATABASE_URL` — sqlite for dev, postgresql for production
- `DOKKAEBI_SESSION_SPLIT_GAP_SECONDS` — idle gap (default 600s) after which a long-lived MCP connection starts a new logged session instead of extending its first one
- `DOKKAEBI_DIGEST_CHAIN` — summarizer fallback, e.g.
  `openai:gpt-4o-mini,anthropic:claude-haiku-3-5,ollama:llama3.2:3b`
  (skips providers without credentials; template digest is the last resort)
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OLLAMA_BASE_URL`/`OLLAMA_HOST` — optional. Env stays the ops default; cloud keys can ALSO be stored in the app (Admin → Models & digests → Provider API keys — write-only, admin-gated; saved wins over env and applies at decision time, no restart). At-rest encryption uses `DOKKAEBI_SECRETS_MASTER_KEY` (raw Fernet key or passphrase) or an auto-generated `dokkaebi-secrets.key` next to the DB — never commit it
- Harness chain (`/harness`): `DOKKAEBI_LMSTUDIO_URL`, `DOKKAEBI_LMSTUDIO_MODEL`, `DOKKAEBI_HARNESS_CHAIN` (left→right fallback, e.g. `lmstudio,openai,anthropic`), `DOKKAEBI_HARNESS_TIMEOUT_SECONDS`, `DOKKAEBI_HARNESS_MAX_TOKENS`, `DOKKAEBI_HARNESS_PROJECT_CARD_LIMIT`
- Embeddings: openai → ollama → **local hash embedder** (always works offline).
  `DOKKAEBI_EMBED_MODEL`, `DOKKAEBI_OLLAMA_EMBED_MODEL`, `DOKKAEBI_EMBED_TIMEOUT_SECONDS`
  (v1 stores vectors as JSON on the event row; pgvector/HNSW is the Postgres scale step)
- `DOKKAEBI_SKILL_MD_PATH` — canonical protocol MD (default `docs/skill/dokkaebi-skill.md`; relative = repo root)
- `DOKKAEBI_SKILL_MD_MAX_BYTES` — size cap for the MD (default 32,768)
- `DOKKAEBI_REQUIRE_LOG_BEFORE_COMPLETE` — hard rule: agent-channel `job_complete` blocked when zero work logged (default `true`; `meta.no_log` escape hatch)

## Status & roadmap

- [x] Core: users/agents/jobs/events, handoff + resume, in-house code review,
      digest worker with fallback chain, MCP + REST + live WS, tests
- [x] Dashboard: glance board (live), job timeline, code review UI, work-log search
- [x] SQL browser (`/sql`): read-only, admin-gated table browser + SELECT console
      with example queries
- [x] Semantic search (portable JSON vectors, openai→ollama→local-hash chain)
      + NL query assistant (`query_ask` / `POST /api/v1/query`) with offline fallback
- [x] Server-served protocol MD: `get_skill_md` tool + `dokkaebi://skill.md` /
      `dokkaebi://skill/version` resources, admin Skill-rules section with
      append-only revisions, Compliance-contract hard rules
- [x] Reporting area (AI-summary delegation): `/reporting` per-project feed, user-selected
      timeframe (1 h → all-time), your own LLM summarizes the archived `ludicrous` record
      (report_requests_pending → report_request_get → report_feed_submit), live in-flight,
      worker reaper for stalled requests, custom-MD template wired but disabled
- [x] AI harness (`/harness`): in-product chat surface — project-grouped chats,
      LM Studio-first model chain with cloud fallback, work-log retrieval fallback
- [x] Provider API keys stored in-app (Admin → Models & digests): write-only,
      admin-gated, saved wins over env, Fernet at-rest encryption
- [ ] Real auth (sessions/OIDC) — replaces test-phase login
- [ ] Scale steps: HA Postgres, event partitioning, pgvector/HNSW, blob offload, Redis queue

## Running the full stack locally

```bash
# terminal 1 — API + worker (dev DB: ./dokkaebi.db)
python -m server
python -m worker

# terminal 2 — dashboard
cd web && npm install && npm run dev   # http://localhost:3000
```

First boot seeds the `admin`/`admin` bootstrap workspace (forced password
change — see [docs/SETUP-ADMIN.md §7](docs/SETUP-ADMIN.md#7-first-login-bootstrap-admin)).
Open signup is **off by default**; other users are created with admin **invite
codes** ([§8](docs/SETUP-ADMIN.md#8-creating-users-invite-codes)).
Demo workloads: `examples/demo_agents.py`, `examples/workflow_demo.py`.

Docs: [end-user setup](docs/SETUP-ENDUSER.md) · [admin setup](docs/SETUP-ADMIN.md)
