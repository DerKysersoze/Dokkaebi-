# Dokkaebi — Admin Setup Guide

> Who this is for: the person **installing, configuring, and operating** a Dokkaebi
> server. After this guide you can: install (local or Docker), log in as the first
> admin, create users, issue agent credentials for desktop apps, and know the
> important operational details.
>
> For the human who *uses* the dashboard and connects their AI apps:
> [SETUP-ENDUSER.md](SETUP-ENDUSER.md).

---

## 1. What you're running

| Component | Stack | Port |
|---|---|---|
| **Gateway** (`server/`) | Python — FastAPI: REST API + WebSocket | **8100** (API docs at `/docs`) |
| **Worker** (`worker/`) | Python: digest fallback chain, embeddings, session reaper | — |
| **MCP server** (`dokkaebi_mcp/`) | Python: stdio (desktop clients) or streamable-HTTP | **8101** (HTTP mode) |
| **Dashboard** (`web/`) | Next.js 15 standalone | **3000** |
| **Store** | SQLite (dev) or PostgreSQL 16 + pgvector (prod) | — |

Design: append-only event log = source of truth; digests precomputed by the worker;
stateless services; one workspace (data silo) per user.

---

## 2. Prerequisites

| Requirement | Notes |
|---|---|
| **Python 3.12** | 3.11+ works, but the Docker image pins 3.12 |
| **Node.js 20+ / npm** | for the dashboard build |
| **Docker** (optional) | Option B below |
| **PostgreSQL 16** (optional) | dev runs on SQLite out of the box; compose ships `pgvector/pgvector:pg16` |
| **LLM API keys** (optional) | `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / Ollama — for LLM digests + semantic search. **Everything has an offline fallback**, so none of this is required to run. |

---

## 3. Install — Option A: local (single machine)

### 3.1 Get the code

```bat
:: Windows
git clone <repo-url> dokkaebi
cd dokkaebi

# macOS / Linux
git clone <repo-url> dokkaebi && cd dokkaebi
```

### 3.2 Python environment

```bat
:: Windows
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# macOS / Linux
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3.3 Dashboard

```bash
cd web
npm install
npm run build        # production standalone build → web/.next/standalone/
cd ..
```

> Don't run `next dev` while the standalone build is your deploy target — a dev
> process clobbers the standalone artifacts (known issue; see §11).

### 3.4 Run the stack

```bat
:: terminal 1 — gateway
.venv\Scripts\python.exe -m server        # :8100

:: terminal 2 — worker (digests / embeddings / reaper)
.venv\Scripts\python.exe -m worker

:: terminal 3 — dashboard
set HOSTNAME=127.0.0.1
set PORT=3000
node web\.next\standalone\server.js       # :3000
```

(macOS/Linux: same, without the `.venv\Scripts\` prefix and `set`.)

**Windows shortcut:** [`dokkaebi.bat`](../dokkaebi.bat) starts/stops/restarts the
whole stack (gateway + worker + dashboard) and reports `status` — it needs the
`.venv` and the standalone build from above.

**MCP server (if desktop clients connect over HTTP instead of stdio):**

```bash
python -m dokkaebi_mcp http     # :8101 — every request needs Authorization: Bearer <token>
```

---

## 4. Install — Option B: Docker (recommended for a real deployment)

```bash
docker compose up --build -d
```

This starts: **db** (`pgvector/pgvector:pg16`, healthchecked) · **api** (alembic
`upgrade head` runs on boot, then uvicorn on :8100) · **worker** · **mcp**
(:8101). The same image + env runs on a VM, AWS, or GCP — only the database URL
and credentials change.

The **dashboard is not part of compose** — build it per §3.3 and serve the
standalone (`node .next/standalone/server.js` with `NEXT_PUBLIC_API_BASE` pointing
at the gateway), or add your own service.

**Verify the store** (optional):

```bash
docker compose exec api alembic upgrade head   # idempotent
```

---

## 5. Required packages

**Python** (from [`requirements.txt`](../requirements.txt)):

| Package | Why |
|---|---|
| `fastapi>=0.115` | the gateway |
| `uvicorn[standard]` | ASGI server |
| `sqlalchemy>=2.0.30` + `alembic` | ORM + migrations |
| `psycopg[binary]>=3.1` | Postgres driver (dev can stay on SQLite) |
| `pydantic>=2.7` + `pydantic-settings` | schemas + env-driven config |
| `httpx` | outbound LLM calls |
| `mcp>=2.3,<3` | MCP SDK (2.x: `FastMCP` → `MCPServer`) |
| `pytest` | the test suite |

**Node** (`web/package.json`): Next.js 15, React, Tailwind 4, `react-markdown`.

**Optional LLM credentials** (env): `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`OLLAMA_BASE_URL`/`OLLAMA_HOST` — digests and embeddings fall back
provider→provider and finally to a **deterministic template digest** + **local
hash embedder**, so the system always works fully offline.

---

## 6. Verify

```bash
pytest -q                  # offline suite (SQLite)
python scripts/smoke.py    # starts the gateway in-process on a temp DB and runs the
                           # full two-agent handoff story over real HTTP
```

---

## 7. First login (bootstrap admin)

On first boot the server guarantees a working bootstrap workspace:

- **username `admin` · password `admin`** — marked **administrator**, with a forced
  password change until the first change. No token is issued before that change,
  so the bootstrap step can never lock you out of your first login.

1. Open `http://localhost:3000` → sign in with `admin` / `admin`.
2. You're **forced to set a new password** — do it now (it's a real account from
   then on; the bootstrap step never touches an existing `admin` account).
3. You now have the **admin console** (top-right **⚙ admin**): invite codes,
   users, MCP tokens, skill rules, reporting template, deployment settings,
   connections.

> Dev shortcut (bypasses the invite flow entirely):
> `python scripts/seed.py <username> [--admin]` — creates a user and prints a
> working token.

---

## 8. Creating users (invite codes)

Account creation is a **deliberate, admin-mediated act**:

1. **⚙ admin → Invite codes** → **`+ mint invite code`**.
2. You get a code shaped `DOK-XXXXX-XXXXX-XXXXX-XXXXX` — **shown once** (stored
   sha256-only). It expires after **7 days** (`DOKKAEBI_INVITE_TTL_DAYS`) or first
   use, whichever comes first.
3. Hand it to the user. They register on the login screen:
   **username + password (≥ 8 chars) + invite code** → their workspace + first token.
   **One code = one workspace.**
4. Track codes in the panel (status: `active · used · expired`, who used which).
   Unused codes can be revoked.

**Password reset (forgot / compromised):** ⚙ admin → Users → the user → *reset
password* → a one-time **OTP code** (30 min, `DOKKAEBI_OTP_TTL_MINUTES`) — choose
whether to also **kill their live tokens** (default ON). The user enters the OTP in
the password field on the login screen + sets a new password.

**View-as:** ⚙ admin → Users → *view-as* → a read-only 2 h token (shown once)
lets you look at their workspace without their credentials.

---

## 9. Connecting an agent — agent credentials

Desktop apps authenticate with **short-lived agent tokens** minted from a
long-lived **agent credential** (Marketo-style `client_credentials`). This is the
recommended identity for MCP hosts — a leaked token dies with its TTL; a leaked
credential is fixed by one rotation.

### 9.1 Issue (the workspace owner does this, via REST)

The agent must exist first — any `agent_register` call (by the app or
`curl POST /api/v1/agents`) creates it.

```bash
# issue (raw secret returned ONCE)
curl -X POST http://localhost:8100/api/v1/agents/<agent_id>/credentials \
     -H "Authorization: Bearer <user_token>" -H "content-type: application/json" \
     -d '{"name": "lm-studio"}'
# → 201 { "secret": "dkb_sc_..." }        ← store it; it is never shown again

# rotate (old secret dies immediately)
curl -X POST http://localhost:8100/api/v1/agents/<agent_id>/credentials/rotate ...

# revoke
curl -X DELETE http://localhost:8100/api/v1/agents/<agent_id>/credentials ...
```

Rules: **one active credential per agent** (issue returns 409 while one is live —
rotate or revoke first). Secrets are stored **sha256-only**; the admin console
(⚙ admin → Users → details) shows metadata and can **revoke** — it never sees the
secret.

### 9.2 How the host uses it

```bash
# the exchange (hosts do this for you):
curl -X POST http://localhost:8100/api/v1/oauth/token \
     -H "content-type: application/json" \
     -d '{"grant_type":"client_credentials",
          "client_id":"<agent_id>",
          "client_secret":"dkb_sc_..."}'
# → 200 { "access_token": "dkb_...", "expires_in": 3600, "scope": "user/agent" }
```

- **stdio hosts** (`python -m dokkaebi_mcp`) skip HTTP entirely: with
  `DOKKAEBI_CLIENT_ID` + `DOKKAEBI_CLIENT_SECRET` in the launcher environment
  (e.g. the `mcp-host.env` that `dok.cmd` loads), the runtime mints **in-process**
  and re-mints automatically within 5 minutes of expiry.
- **Agent tokens are valid on the MCP surface only** — REST routes refuse them
  with 403. They resolve to the agent's principal (scoped to the owning user), so
  per-user isolation is preserved.
- **User tokens** (`dkb_…` from login/seed) work everywhere (REST + MCP) and are
  the simplest path for one-off clients; TTL-bound like everything else.

---

## 10. Admin console tour (⚙ admin)

| Panel | What it does |
|---|---|
| **Overview** | db backend, workspace counts, worker queue (pending/failed), API version |
| **Status · Connections** | every MCP client handshake in one place (client, times, call counts, first job) + per-session call logs |
| **You** | user-level rows: board & display (which surface opens), digest preference |
| **Invite codes** | mint / list / revoke (see §8) |
| **Users** | all workspaces: reset passwords (OTP + kill-tokens), view-as, per-user settings & credential metadata, credential revoke |
| **MCP tokens** | top-right **MCP** button — generate, reveal once, revoke the MCP-surface tokens clients authenticate with |
| **Skill rules** | the protocol MD every connecting client follows — served by the server, versioned history, editable here |
| **Reporting template** | custom MD for the AI-summary report — wired; the editor ships in a later phase |
| **Deployment settings** | runtime overrides of the `DOKKAEBI_*` defaults (digest chain, TTLs, …) — saved overrides win for new work; env stays the source of defaults (12-factor) |

![Admin console — overview and connections on one scroll](screenshots/admin.png)

*The admin console (`/admin`) — everything on one scroll: status, connections,
invite codes, user administration, skill rules, reporting template, and
deployment settings. MCP tokens live in the top-right **MCP** button.*

![Admin console — Users section](screenshots/admin-users.png)

**Users** — reset passwords, view a workspace read-only, inspect per-user
settings & credentials, revoke.

![Admin console — Skill rules section](screenshots/admin-skill.png)

**Skill rules** — the served protocol MD, with revision history.

![Admin console — Reporting template section](screenshots/admin-template.png)

**Reporting template** — custom MD for AI-summary reports.

![MCP tokens panel — generate, reveal once, revoke](screenshots/admin-mcp.png)

**MCP tokens** (top-right **MCP** button) — generate, reveal once, revoke.

Plus, outside the console: **SQL browser** at `/sql` — admin-gated, read-only
table browser + SELECT console.

![SQL browser — table browser and SELECT console](screenshots/sql.png)

---

## 11. Important good-to-knows

### Security

- **Never commit secrets.** `.gitignore` already excludes `.env`, `mcp-host.env`,
  `*.db`, `*.log`, token caches. The `dok.cmd` launcher deliberately hardcodes no
  token.
- **Tokens**: session tokens **coexist** — signing in again never kills an
  existing session and never 409s; expiry is enforced at auth time (`401`), MCP
  tokens can be revoked from the console, and the worker purges expired rows as
  cleanup, not as the security boundary.
- **Passwords**: scrypt-hashed. **Invite codes & agent secrets**: sha256-only,
  shown exactly once.
- **Uniform 401s** on login/mint — no username/secret enumeration.
- Agent tokens ≠ user tokens (MCP surface only, 403 on REST).

### Data & backups

- **SQLite (dev)**: everything in `./dokkaebi.db`. Back up by **copying the file**
  (quiesce writers first). Restore by replacing it before boot.
- **Postgres (prod)**: standard `pg_dump` / restore.
- **Append-only by design**: the event log is the source of truth — there is
  deliberately **no job-delete endpoint**; purge test artifacts at the DB level if
  ever needed. Reports archives (project summaries) are append-only too.
- Diffs > 256 KB (`DOKKAEBI_DIFF_INLINE_MAX`) are truncated inline with a warning
  flag.

### Offline-first

- Digests: `DOKKAEBI_DIGEST_CHAIN` (e.g. `openai:gpt-4o-mini,anthropic:claude-haiku-3-5,ollama:llama3.2:3b`)
  → providers without credentials are skipped → **template digest** is the floor.
- Embeddings: openai → ollama → **local hash embedder** (deterministic, offline).
  Semantic search and `query_ask` therefore always have *an* answer — quality
  scales with the keys you add.

### MCP sessions (long-lived hosts like LM Studio)

- The server **auto-records** every connection: handshake (client name/version),
  every tool call (success or error), and close — linked to the first job created
  on the session. You'll see many sessions for one app: by design.
- **Session split**: a request arriving > `DOKKAEBI_SESSION_SPLIT_GAP_SECONDS`
  (default 600 s) after the previous one starts a **new** logged session instead of
  extending the first.
- **Reaper**: idle HTTP sessions close after `DOKKAEBI_REAPER_IDLE_SECONDS`
  (default 900 s); observed activity re-opens a row rather than leaving post-mortem
  counts.

### Ports & processes

- **8100** gateway (REST + WS, `/docs`) · **8101** MCP streamable-HTTP · **3000**
  dashboard. Stale processes are the #1 "it's broken" cause — `dokkaebi.bat stop`
  or kill `python -m server` / `node …/standalone/server.js` explicitly, then
  restart.
- Standalone web: set `HOSTNAME=127.0.0.1` or it binds IPv6-only and local HTTP
  clients fail.

### Configuration

All `DOKKAEBI_*` (see [`.env.example`](../.env.example) for the full list):
`DATABASE_URL` · `API_HOST/PORT` · `MCP_HOST/PORT` · `ALLOW_OPEN_SIGNUP` (default
**false** — open passwordless signup is dev/test only) · `INVITE_TTL_DAYS` (7) ·
`OTP_TTL_MINUTES` (30) · `VIEW_AS_TTL_HOURS` (2) · `DIFF_INLINE_MAX` · `LOG_LEVEL` ·
`SESSION_SPLIT_GAP_SECONDS` (600) · `REAPER_IDLE_SECONDS` (900) · `DIGEST_CHAIN` ·
`EMBED_MODEL` / `OLLAMA_EMBED_MODEL` / `EMBED_TIMEOUT_SECONDS` ·
`GATEWAY_UPSTREAM` / `GATEWAY_TIMEOUT_SECONDS` (P4 LLM gateway — an
OpenAI-compatible pass-through in front of local inference).

### LLM gateway (P4)

`DOKKAEBI_GATEWAY_UPSTREAM` points the built-in OpenAI-compatible proxy at your
local inference endpoint (e.g. Ollama `http://localhost:11434/v1`); clients point
their `base_url` at the dokkaebi port. See [gateway-proxy.md](gateway-proxy.md).

### Testing & demo data

- `pytest -q` — offline, SQLite, safe to run anywhere.
- `scripts/smoke.py` — end-to-end two-agent handoff over real HTTP (temp DB).
- `scripts/seed_fake_data.py`, `examples/demo_agents.py`, `examples/workflow_demo.py`
  — demo workloads for the board/swarm view.

---

## 12. Troubleshooting

| Symptom | Cause → fix |
|---|---|
| **401 at login** | wrong password / no password (legacy token-only account — authenticate with the token) / expired or revoked token. |
| **403 "password change required"** | forced change not done yet → set a new password on the login screen. |
| **403 on a REST call with an agent token** | by design — agent tokens are MCP-surface only; use a user token on REST. |
| **500 from an old-looking endpoint** | a stale gateway from before a feature shipped still owns :8100 → restart `python -m server`. |
| **Web 400s on `/_next/static/*`**, app stuck at the loading placeholder | a `next dev` process clobbered the standalone build → kill dev processes, `rm -rf web/.next`, `npm run build`, re-copy statics (`web/.next/static` → `web/.next/standalone/.next/static`, `web/public` → `web/.next/standalone/public`), restart. |
| **Port 8100/3000 in use** | stale python/node → `dokkaebi.bat stop` (or kill by port), then start. |
| **`dok.cmd` fails: token not set** | set `DOKKAEBI_TOKEN` or create `mcp-host.env` (see `mcp-host.env.example`) next to the launcher. |
| **Digests say "template" model** | expected offline, or no provider in `DOKKAEBI_DIGEST_CHAIN` has credentials — add keys or accept the deterministic floor. |

---

## 13. Updating a deployment

```bash
git pull
pip install -r requirements.txt
# Postgres: alembic upgrade head   (SQLite auto-migrates at boot)
cd web && npm ci && npm run build && cd ..
# restart gateway + worker + web (dokkaebi.bat restart on Windows)
```

Migrations are additive and idempotent at boot (`server/main.py` lifespan); the
alembic chain under [`migrations/`](../migrations/) is the formal record.

---

## More reading

- [SETUP-ENDUSER.md](SETUP-ENDUSER.md) — skill install, desktop apps, bubbles & swarms
- [README.md](../README.md) — the agent contract (MCP tools)
