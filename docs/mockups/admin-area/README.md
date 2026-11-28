# Admin area — "where the machine itself lives"

> Status: **PROPOSAL B IMPLEMENTED — P0 + P1 SHIPPED** (2026-11-21) · dedicated `/admin`
> route console; two-tier settings per user feedback; session `hide` pulled up to P1
> and shipped. Follows [project-folders.md](../../project-folders.md) and
> [workflow-job-cards.md](../../workflow-job-cards.md).

Open the file directly in a browser (no build step):

| File | Proposal | Status |
|---|---|---|
| [proposal-b-route.html](proposal-b-route.html) | **B · Route console** — dedicated `/admin` page, left nav, everything on one scroll; settings split into **You** (user-level) and **Deployment** (admin-level). | ✅ selected 2026-11-21 · implemented (P0+P1, `web/app/admin/page.tsx`) |
| [proposal-a-modal.html](proposal-a-modal.html) | A · Modal console — tabs: Overview / Connections / Settings. | superseded by B |

Shared assets: [shared.css](shared.css) (the live dashboard's design system).
All data rendered here is **real**, pulled from the local `dokkaebi.db`
(sessions, agents, users, settings defaults from `.env.example`).

---

## The problem with today's UI

1. **MCP sessions pollute the work tree.** Every LM Studio handshake logs a
   session row; without a linked job it lands in **Unsorted** (sidebar) as an
   "orphan session" with a move affordance — but these are *connections to the
   machine*, not units of work. Sorting them into project folders is a category
   error: they don't belong anywhere near jobs.

2. **Configuration is invisible, and has no tiers.** Every tunable lives only in
   env vars or Python source (the reaper's 900s idle is hardcoded). And there's
   no distinction between *what I want for my work* (my digest model, my board
   defaults, my tokens) and *how the deployment runs* (signup, chains, limits).

3. **No system health surface.** Gateway/worker/store/feed state has no UI — logs are the only window.

## The fix (decision set)

| # | Decision | Detail |
|---|---|---|
| 1 | **Entry point** | `⚙ admin` button in the header's right cluster, between username and "log off", on every page (user cluster lifted into the shared app shell). It leads to the **dedicated `/admin` route** (Proposal B) — not a modal. |
| 2 | **Orphan sessions leave Unsorted** | Jobs are the only thing that lands in Unsorted. Orphan *connections* move to **Admin → Connections**: system records, not work to file. Linked sessions stay under their job; the session "move" affordance is retired. |
| 3 | **Two tiers of settings** | **You (user-level):** board defaults, digest preference, glance-strip display, your PATs — anyone with a token can set these for their workspace only. **Deployment (admin-level):** open signup, default chains & timeouts, session behavior, storage limits, workspaces directory — writes require the admin role; everyone may read effective values. |
| 4 | **Minimal role, not an RBAC system** | One flag: `users.is_admin`. v1 promotion = seed script (`scripts/seed.py alice --admin`) or "make admin" by an existing admin (P2). Admin endpoints return 403 for non-admins. Full roles/billing arrive with real auth. |
| 5 | **Settings persist as scoped overrides** | One `settings` table, two scopes: `user_id NULL` = deployment-level, set = per-user (`UNIQUE(key, user_id)`). Resolution: *saved override → env/default*; ops stays 12-factor. Each row shows its source + reset-to-env. Worker & MCP server re-read at decision time (single-row reads, no cache dance). |
| 6 | **User digest preference rides the admin chain** | Deployment defines the ordered fallback chain + which providers have credentials; a user may pin their *first hop* to any provider:model with available credentials — falls back down the chain automatically. User can't enable what the deployment hasn't provisioned. |

## What goes in /admin (content map)

**Console (everyone)**
- **Status** — gateway/worker/store/live-feed; workspace rollup + role chip (`demo · administrator`); agent roster. Read-only.
- **Connections** — *the requested home for `lmstudio-mcp-server-session`*: full session log
  (client name+version, transport, window/duration, calls, errors, first-job link),
  filters All/Live/Ended + client search (+ show-hidden toggle). Row action:
  `hide` / `unhide` (**shipped — P1**, soft flag, never deletes); `link…` deferred to P2.

**You — user-level settings** (`GET/PUT /api/v1/settings`, own rows only)
- **Board & display** — default status filter, group-by-workflow, MCP glance strip on/off + row count. All persisted per user now; the board reads them at open.
- **Digest preference** — "summarize my jobs with…" picker over admin-provisioned providers; chain fallback preserved.
- **Your tokens** — PAT list / issue / revoke (+ `last_used_at`, P1).

**Deployment — admin-level settings** (`/api/v1/admin/*`, 403 without role)
- **Access & signup** — open-signup toggle (test mode off ⇒ login-only with real auth).
- **Models & digests** — default fallback chain editor, LLM timeout, embed model+timeout, deployment provider credentials (masked set/clear; env stays the ops path).
- **MCP session behavior** — long-lived split gap (`session_split_gap_seconds`), stale-session reaper idle (today hardcoded 900s → setting).
- **Storage & limits** — max inline diff; retention TTLs for events/sessions (P2 + worker purge job).
- **Workspaces directory** (P2) — user list with jobs/cost rollups, suspend/enable, promote admin.

## API sketch

User-level (any valid token; rows scoped to self):

| Endpoint | Purpose | Phase |
|---|---|---|
| `GET  /api/v1/settings` · `PUT /api/v1/settings {key: value}` | board/display prefs, digest pref; unknown keys → 400 | P1 |
| `GET/POST/DELETE /api/v1/tokens…` | own PATs (+ `tokens.last_used_at`) | P1 |

Admin-level (role-gated):

| Endpoint | Purpose | Phase |
|---|---|---|
| `GET  /admin/sessions?state=all\|live&client=&limit=` | full connection log, not just orphans | **P0** |
| `GET  /admin/overview` | gateway/worker/store/feed status + rollups | P1 |
| `GET/PUT /admin/settings` | deployment-scope overrides (global row of the same table) | P1 |
| `PATCH /admin/sessions/{id}/hidden` `{hidden: bool}` | suppress a connection (console + board strip); record never deleted — owners own rows, admins any | **P1 · shipped** |
| `POST /admin/sessions/{id}/link` `{job_id}` | attach an orphan to a known job | P2 |
| `GET  /admin/users` · `PATCH /admin/users/{id} {suspended, is_admin}` | workspaces directory | P2 |

Existing endpoints affected: `folders_summary()` stops counting orphan sessions
(rail = jobs only); `POST /api/v1/sessions/{id}/move` retired.

## Data model deltas

- **New table `settings`**: `key · value JSON · user_id FK users (NULL = deployment) · updated_by FK · updated_at`, `UNIQUE(key, user_id)` + filtered unique index on the deployment tier (SQLite/Postgres treat NULLs as distinct in composite uniques) — one table serves both tiers.
- `users.is_admin Boolean default false`.
- `mcp_sessions.hidden Boolean default false` (**P1**) — view-level suppression, no deletes.
- `tokens.last_used_at DateTime nullable` + touch-on-authenticate (P1).
- No schema change needed for P0's session list — reuses existing rows.

## Build phases

**P0 — the ask (surgical).** `/admin` route per Proposal B with **Connections**
tab + Status; `⚙ admin` header button on every page; backend `GET /admin/sessions`;
`folders_summary()` drops orphan counts; deprecate session-move endpoint.
(No role gate yet needed — Connections/Status are workspace-scoped reads.)

**P1 — two-tier settings · SHIPPED.** `settings` table + alembic migration
(`0007_admin_settings`, incl. the deployment-tier uniqueness guard); `users.is_admin`
+ seed flag (`scripts/seed.py <user> --admin` also promotes existing users);
user-level GET/PUT + board/display prefs (board reads them at open) + digest preference
honored by the worker (`[user pref] → deployment chain` resolution —
`core/settings.digest_chain_entries`); admin-level GET/PUT with per-key validators,
`null` resets a key to its env default; split gap + reaper idle resolved live by the
MCP server & worker (no restart); token list/issue/revoke with self-lockout guard;
403 gate on all `/admin/settings` writes; **session `hide` pulled up from P2**
(`PATCH /admin/sessions/{id}`, owners own rows · admins any, hidden excluded from
`/sessions` and the console default view).

**P2 — SaaS polish (deferred).** Session `link…`, retention TTLs + purge job, provider
credential management (masked), workspaces directory (suspend/promote), audit of
admin writes (`settings.updated_by/at` already records who/when).

## Out of scope (this pass)

- Full RBAC / role matrix (one boolean is enough until real auth lands).
- Multi-deployment fleet views, rate-limit editing, billing.
- Agent-side tools to manage sessions or settings (human actions only).

## Open questions (answered during build)

1. Keep the board's *MCP sessions glance strip* as a live-glance that links into
   Admin — or pull every session surface fully inside `/admin`? → **Kept**, with an
   `admin console →` link, and visibility + row count are user-level settings (shipped).
2. Should `hide` (suppress accidental empty connections) move up to P1, given LM Studio opens one on every restart? → **Yes — user instruction; shipped in P1.**
