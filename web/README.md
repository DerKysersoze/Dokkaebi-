# web/ — Dashboard

Next.js 15 + Tailwind 4 + react-markdown. Consumes the gateway REST + `WS /ws`.

- `/` — login (username → token) + the board, two surfaces (unified surface bar
  across the app, or **Admin → Board & display**): **grid** (default — the approved
  nav-unification bucket/minicard grid: project buckets with job minicards,
  incoming dock, pins/groups, shared-with pips, project actions — see below) and
  **board** (classic — live job cards with digests, status/progress, attribution,
  code-review badges, filters, work-log search)
- `/job/[id]` — timeline, in-house code review (approve / request changes / reject +
  comments), handoff context.md + diff + chain, resume instructions
- `/admin` — route console: status, connections (MCP sessions), call logs
- live updates via WebSocket (debounced refetch)

## Copy rule (no planning vocabulary in UI text)

User-facing text — labels, buttons, tooltips, badges, toasts — must read as
the product, not the project plan. Banned in rendered text: doc paths
(`docs/...`), phase numbers ("phase 1", "later phase"), decision numbers
("decision 5"), proposal names ("Proposal B"), and build-state shorthand
("wired, disabled"). Say status plainly instead — "coming soon", "ships in
a later release". Code comments may cite the planning docs; rendered text
may not.

## Surfaces (grid · board)

One unified surface bar across the app (board · job · reporting · admin); the
surface switch lives in that bar and in **Admin → Board & display**. The bar is
shell-owned: `AppShell` renders a full-width sticky slot (`#surface-bar-slot`)
right of the app rail and every page's `SurfaceBar` portals into it — so it
spans rail→window edge on every surface, including the ones that also show the
containers rail (board-kanban, /reporting). The slot height is published as
`--surfacebar-h`, which the containers rail and full-height page roots reserve
via `calc(100vh - var(--surfacebar-h))`.

- **grid** (default) — the approved nav-unification bucket/minicard grid
  (mockups: `docs/mockups/nav-unification/`; engine: `web/public/grid-cards/`;
  thin React shell: `web/components/grid/GridCardsShell.tsx`):
  - **Buckets** = projects (0-job projects render too), 6 minicards each with a
    `+N more` note (the bucket header opens the full list); mutual swarms render
    dashed/violet with a 2-card cap; pinned buckets show their top 2 (running
    work first)
  - **Incoming dock** (left) = unsorted work — its own scroll pane, the header
    stays put; groups cycle A–Z / activity (collapsible); A–Z jump rail;
    search; new project (name + goal) inline
  - **Move** — every card has a Move-to… menu (shared React `MoveMenu`: active
    projects + mutual swarms, unsorted, or create-a-project + file it there;
    Undo toast)
  - **Project actions** — the bucket's more menu (shared React `ProjectMenu`):
    *Mark as delivered…* (locked, read-only) and *Archive…*, each a two-step
    confirm with Undo (restore / unarchive); the Delivered and Archived boards
    offer *Restore to active*
  - **Shared with** — the bucket header shows member pips (owner ringed + up to
    3 more + `+N`); an owner-only project shows the single owner pip
  - **Project detail** — the bucket header opens **SwarmCard**: goal (endstate:
    human-set, `⛨ human-approved` badge, `set by · when`, append-only change
    history (clears included); agents can never write it), acceptable work types
    (soft filter — mismatching jobs are flagged amber, never blocked),
    time-frame lens `1h | 1d | 1w | 1q` (default `1w`) scoping the job list,
    job list (status, agent, cost; row click → job detail), **summary reports**
    `detailed | ludicrous` only (short/medium retired 2026-11-27 — API
    included) generated on demand **from the lens** (LLM, or deterministic
    `template` when no LLM is reachable; `ludicrous` = full structured record,
    no LLM) with an accountability header (level · window · model ·
    jobs/events · by · when), and the report **archive** (append-only, no
    delete; newest-first, click to load any past report inline)
  - **Mutual detail** — MutualCard: the swarm's jobs + **Shared to** (the
    projects using an asset from the swarm, each linking back to that project's
    card on the grid)
  - `?scale=1` previews the approved scaling set: 50 projects × 20 jobs +
    10 mutual swarms × 5 jobs (deterministic, labeled)
- **board** (classic) — live job cards with digests, status/progress,
  attribution, code-review badges, filters, work-log search

The legacy **swarm** (draggable circles) and **graph** (ComfyUI canvas)
surfaces are retired (2026-12-04) — SwarmCard remains as the grid's
project-detail window and all project data is untouched; a saved
"swarm"/"graph" surface pref migrates to "grid" (`web/lib/swarm.ts` →
`loadSwarm`).

Surface state (pins, groups, collapse, the grid/board choice) persists in
`localStorage` with a deterministic default fallback; the server never stores
layout.

Run: `npm install && npm run dev` (or `npm run build && npm run start`),
API base via `NEXT_PUBLIC_API_BASE` (default `http://localhost:8100`).
