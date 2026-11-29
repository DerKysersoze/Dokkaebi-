# Dokkaebi — Agentic Work Observatory

<p align="center">
  <img src="Images/Logos/dokkaebi_02.png" alt="Dokkaebi logo" width="256">
</p>

## <p align="center">**NOTE: THIS IS EARLY PRE-RELEASE AND WILL HAVE ISSUES**</p>
## <p align="center">**I do not recommend deploying outside of testing environments until 1.0 release**</p>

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

## Setup guides

| You are… | Read |
|---|---|
| An **end user** — connecting an AI app (LM Studio / Claude Desktop / function-calling), installing the Dokkaebi skill (the MD), using **project bubbles & mutual swarms** | [docs/SETUP-ENDUSER.md](docs/SETUP-ENDUSER.md) |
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

**Full test suite** (offline, SQLite):

```bash
pytest -q
```

## Quickstart (Docker: local-first, same image on VM/AWS/GCP)

```bash
docker compose up --build -d
docker compose exec api alembic upgrade head   # applied automatically on boot
curl -X POST localhost:8100/api/v1/users -d '{"username":"alice"}' -H 'content-type: application/json'
```

## The agent contract (MCP tools)

| Tool | When |
|---|---|
| `agent_register` | once per agent identity (name + provider + model) |
| `job_create` | start of work: task, repo, branch, base; set `work_type` (code / debug / research / writing / data / ops / review / support / planning) when you know it — otherwise Dokkaebi infers it from your `data` keys; optionally set `project` — the board's left-rail container ([Project Folders](docs/project-folders.md); falls back to repo → Unsorted, and unsorted work can be moved in the sidebar) |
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
  builds the outcome line from them. Full per-type table:
  [docs/CONTEXT_MD_SPEC.md — Logging convention per workflow](docs/CONTEXT_MD_SPEC.md#logging-convention-per-workflow).
- **Rules of thumb:** one fact per key, one line per value, keys `snake_case`.
  A job that logs nothing still renders fine — the card falls back to the
digest headline and the generic phase shape.

Design: [docs/workflow-job-cards.md](docs/workflow-job-cards.md) ·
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

One token per user (`dkb_…`), bearer on every call. Agents belong to a user;
jobs belong to an agent — so the record always answers *"which user's which
agent did this"*. Users only see their own data (403 otherwise).

### Token lifecycle

- **One live user token per workspace.** `POST /api/v1/users` (login) issues a
  token only when none is live; while one exists it returns **409** — use the
  stored raw key, or replace it with *"+ new token"* in the admin console, which
  **rotates** (old key dies, one fresh row is issued). Tokens are never stacked.
- **Tokens expire.** Every issued token carries `expires_at` — default **1 h**,
  configurable per deployment in the admin console (*Tokens & auth → Token TTL*).
  Expiry is enforced at auth time (an expired token is 401); the worker purges
  expired rows as cleanup, never as the security boundary.
- **The admin console names who each token was issued to** — `user:<username>`
  for workspace tokens, `agent:<agent_name>` for agent tokens.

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
  and re-mints automatically when within 5 minutes of expiry.
- A leaked token dies with its TTL (default 1 h); a leaked credential is fixed
  by one rotation.

## Configuration

Everything is env-driven (`DOKKAEBI_` prefix, see `.env.example`):

- `DOKKAEBI_DATABASE_URL` — sqlite for dev, postgresql for production
- `DOKKAEBI_SESSION_SPLIT_GAP_SECONDS` — idle gap (default 600s) after which a long-lived MCP connection starts a new logged session instead of extending its first one
- `DOKKAEBI_DIGEST_CHAIN` — summarizer fallback, e.g.
  `openai:gpt-4o-mini,anthropic:claude-haiku-3-5,ollama:llama3.2:3b`
  (skips providers without credentials; template digest is the last resort)
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OLLAMA_BASE_URL`/`OLLAMA_HOST` — optional
- Embeddings: openai → ollama → **local hash embedder** (always works offline).
  `DOKKAEBI_EMBED_MODEL`, `DOKKAEBI_OLLAMA_EMBED_MODEL`, `DOKKAEBI_EMBED_TIMEOUT_SECONDS`
  (v1 stores vectors as JSON on the event row; pgvector/HNSW is the Postgres scale step)

## Status & roadmap

- [x] Core: users/agents/jobs/events, handoff + resume, in-house code review,
      digest worker with fallback chain, MCP + REST + live WS, tests
- [x] Dashboard: glance board (live), job timeline, code review UI, work-log search
- [x] SQL browser (`/sql`, [docs/sql-browser.md](docs/sql-browser.md)): read-only,
      admin-gated table browser + SELECT console with example queries
- [x] Semantic search (portable JSON vectors, openai→ollama→local-hash chain)
      + NL query assistant (`query_ask` / `POST /api/v1/query`) with offline fallback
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

Docs: [end-user setup](docs/SETUP-ENDUSER.md) · [admin setup](docs/SETUP-ADMIN.md) · [architecture](docs/ARCHITECTURE.md) · [context.md spec](docs/CONTEXT_MD_SPEC.md) · [plan](PLAN.md)
