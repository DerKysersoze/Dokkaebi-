# Project Folders — containers for all work

> Status: **approved 2026-11-21** (answers to the four open questions) · builds on
> [workflow-job-cards.md](workflow-job-cards.md) (Variant C becomes the card foundation).

## Concept

The board gains a left rail: a vertical, scrollable folder tree that is the
**container of all work**. Top level = project folders; inside each folder,
every agent/session job for that project — **project-scoped, not agent-scoped**.
Clicking a folder filters the board to that container's work.

```
┌───────────────┬──────────────────────────────────────────────┐
│ ▾ Dokkaebi    │  [Variant-C cards: jobs in this folder]       │
│   ● Fix heartbeat (debug) #a1b2c3                             │
│     └ via Claude Desktop · 14 calls #s-9f8e7d                 │
│   ● Retry backoff (code, active)                              │
│ ▾ LM Studio MCP                                               │
│   ● stdio fix (debug)                                         │
│ ▸ Unsorted            ← jobs/sessions with no project yet     │
│   ● orphan session · LM Studio #s-12ab34  → move…             │
└───────────────┴──────────────────────────────────────────────┘
```

> *Superseded by the [admin-area](mockups/admin-area/README.md) pass: Unsorted holds **jobs** only — orphan sessions (connections) are system records, now shown in the Admin console (`/admin`).*

## Decisions (user-approved)

| # | Question | Decision |
|---|---|---|
| 1 | What makes a folder? | `project` name declared at `job_create`; else fall back to the job's `repo`; else **Unsorted**. Sidebar allows moving Unsorted jobs/sessions between folders *(superseded by the [admin-area](mockups/admin-area/README.md) pass — rail moves jobs only)*. |
| 2 | Depth | One level: project → jobs (nesting deferred). |
| 3 | Sessions in folders? | Linked sessions show attached under their job only. Orphaned sessions (no linked job) land in **Unsorted** for future sorting — movable like jobs *(superseded by the [admin-area](mockups/admin-area/README.md) pass — orphan connections now live in the Admin console `/admin`)*. |
| 4 | Folder click | Filters the board to that folder's work; an "all work" root clears it. |

**Watermark.** Every tree entry (job *or* session) carries its stable unique id:
full UUID in `title`, short `#a1b2c3` visible on the row. Moves target that id, so
any item is traceable to its record wherever it lands. (Interpreting “each agent
session should watermark a unique identifier” as identity-stamped entries — say
the word if you meant per-session project tokens instead.)

## Data model

- `jobs.project` — nullable `String(120)`. Explicit container, wins over repo.
- `mcp_sessions.project` — nullable `String(120)`, for sorting orphaned sessions.
- Folder resolution (single source in `core/folders.py`):
  - job → `(project or "").strip() || repo.strip() || "Unsorted"`
  - session → own `project` if set; else its linked job's folder; else `"Unsorted"`
- `"unsorted"` is reserved: creating/moving to it by name is rejected (409).
- Migration **0006_project_folders** adds both columns (+ index on `jobs.project`).

## API

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/jobs` — new optional `project` field | declare the container at create time (MCP: `job_create(project=…)`) |
| `GET /api/v1/folders?limit=` | `{folders: [{name, jobs, active_jobs}]}` for the rail — **jobs only**; orphan MCP sessions live in the Admin console ([admin-area](mockups/admin-area/README.md)) |
| `POST /api/v1/jobs/{id}/move` — `{project: string}` | move a job (set or clear with `""` → falls back to repo/Unsorted) |
| ~~`POST /api/v1/sessions/{id}/move`~~ | **retired** by the admin-area pass — connections are system records, not work to file; Unsorted holds jobs only |
| `_job_view` gains `project`, `folder`; session views gain `folder` + `orphan` | client never re-resolves |

Attribution unchanged: moves only touch the owner's own rows (403 otherwise).

## Web

- **Variant C port** — `JobCard` in `web/app/page.tsx` becomes the editorial
  composition from [mockups/job-card/variant-c-editorial.html](mockups/job-card/variant-c-editorial.html):
  type tab, headline task, tone-tinted outcome panel, key/value fact rows, slim
  shape strip. Same data props — no new plumbing.
- **Sidebar** (`web/components/Sidebar.tsx`) — sticky left column (~264px),
  collapsible on narrow screens: `all work` root · folder headers with counts
  (expand/collapse) · job rows (status dot, type icon, task, `#id`) · linked
  sessions as indented sub-rows under their job · orphan sessions in Unsorted.
  Move affordance (`→`) on hover for any row: pick an existing folder or type a
  new name → move endpoint. Board filters (status/agent/workflow/search) stay,
  orthogonal to the folder filter.

## Out of scope (this pass)

- Nested folders; per-folder settings/archive; cross-user shared projects;
  agent-side `job_move` MCP tool (sorting is a human action for now — agents
  declare at create time).

## Implementation log (2026-11-21)

**Backend.** `jobs.project` + `mcp_sessions.project` (migration
`0006_project_folders`, applied to the dev DB); `JobCreate.project` /
`MoveProject`; `resolve_folder` as the single source of truth
(`project → repo → Unsorted`); `move_job` / `move_session` (metadata-only,
no event appended, reserved name 409, linked sessions 409) and
`folders_summary` in [core/service.py](../core/service.py); routes
`GET /api/v1/folders`, `POST /jobs/{id}/move`,
`POST /sessions/{id}/move` + `?folder=` on the board list in
[server/main.py](../server/main.py); `job_create(project=…)` contract in
[dokkaebi_mcp/server.py](../dokkaebi_mcp/server.py) and
[examples/rest_client.py](../examples/rest_client.py).

**Tests.** [tests/test_folders.py](../tests/test_folders.py) — resolution
precedence, create/reject/fallbacks, rail counts + ordering, `?folder=`
filter (incl. repo-fallback + case-insensitive), job move set/clear/403/
reserved, orphan-session sort + reserved + 403, linked-session 409.
Full suite: **44 passed**, `scripts/smoke.py` clean.

**Fixes found while verifying.** (1) `list_jobs` was missing the `folder`
parameter that `main.py` already passes — `/jobs?folder=…` would have 500'd;
added per-view filtering in the same pattern as `work_type`. (2) A gateway
from before this feature still held :8100 and served old views — restarted
via `.venv/Scripts/python.exe -m server.main` after killing the stale PID.

**Web.** [web/lib/api.ts](../web/lib/api.ts): `project`/`folder` on Job,
`orphan`/`project`/`folder` on MCPSession, plus `folders()`,
`moveJob()`, `moveSession()`. [web/app/page.tsx](../web/app/page.tsx):
`JobCard` is now **Variant C** (type tab with per-workflow accent from the
mockup's PANEL map · headline task · tone-tinted outcome panel · key/value
fact rows · slim labeled shape strip · bar + count label · who/flags/cost
meta line — `stale` kept as a meta chip). Board filters by `j.folder`
(client-side, orthogonal to status/agent/workflow/search); narrow screens
gain an `lg:hidden` folder select. [web/components/Sidebar.tsx](../web/components/Sidebar.tsx):
sticky 264px rail — `all work` root · folder headers with counts +
expand/collapse (server order, Unsorted last) · job rows (status dot, type
icon, task, `#id6`, full id in title) · linked sessions as indented sub-rows
under their job. Move affordance on hover for **Unsorted jobs**: existing-folder
select or free-text new folder; success re-pulls board + rail.
(Orphan-session rows + their move affordance were retired by the admin-area pass —
connections now live in `web/app/admin`.)

**Demo state.** `bionic` workspace: *Dokkaebi gateway* (heartbeat fix, MCP
session logging), *LM Studio MCP* (client connection failure),
*dokkaebi* / *Proj-dokkaebi* (repo fallbacks) — and Unsorted keeps the
data/writing/research jobs for the move UI to sort. The orphaned
`lmstudio-mcp-server-session` rows moved out of the rail into the Admin console's
Connections section (`/admin`).

**Verification.** `pytest -q` green · `npx tsc --noEmit` clean ·
`npm run build` clean (Next 15.5, `/` static + `/job/[id]`).
