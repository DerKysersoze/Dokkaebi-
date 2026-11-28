# web/ — Dashboard

Next.js 15 + Tailwind 4 + react-markdown. Consumes the gateway REST + `WS /ws`.

- `/` — login (username → token) + at-a-glance board: live job cards with digests,
  status/progress, attribution, code-review badges, filters, work-log search
  — plus the **swarm view** (toggle, top right): projects as draggable circles on a
  canvas, unsorted work in the left tray, live streaming edges between circles with
  active work (see below)
- `/job/[id]` — timeline, in-house code review (approve / request changes / reject +
  comments), handoff context.md + diff + chain, resume instructions
- `/admin` — route console: status, connections (MCP sessions), call logs
- live updates via WebSocket (debounced refetch)

## Swarm view (project-swarm)

The at-a-glance board has a **swarm / board toggle** (top right). The swarm view is
the project-level picture, built per
[`docs/project-swarm.md`](../docs/project-swarm.md) (delivered 2026-11-25, 7 phases):

- **Circles** = projects (folders ∪ created projects — 0-job projects render too),
  draggable, sized by job count, chips = the jobs inside
- **Unsorted tray** (left) = work not filed anywhere; collapsible to free canvas
  space; drag cards from the tray onto a circle to file them, or onto the dashed
  circle to **start a project** (name + goal + acceptable work types, or create +
  file the dropped job in one step; 409 → attach mode)
- **Live** circles (active/handoff work) glow and stream animated edges to each
  other; selecting a circle shifts focus (scale + dim siblings)
- **Sharing** — shared projects wear a distinct double-ring + `⇄ shared` badge and
  show member pips (owner + up to 2 more + `+N`); v1 = marker only, no cross-user
  data access
- **SwarmCard** (the `⤢ open` button on a circle) — the project detail window:
  - goal (endstate): human-set, `⛨ human-approved` badge, `set by · when`,
    append-only change history (clears included); agents can never write it
  - acceptable work types: soft filter — mismatching jobs are flagged amber
    `⚠ outside filter`, never blocked
  - time-frame lens `1h | 1d | 1w | 1q` (default `1w`) scoping the job list
  - job list: status, agent, cost; row click → job popup with the move select
  - **summary reports**: `detailed | ludicrous` only (short/medium retired
    2026-11-27 — API included) generated on demand **from the lens** (LLM, or
    deterministic `template` when no LLM is reachable; `ludicrous` = full
    structured record, no LLM), rendered with an accountability header
    (level · window · model · jobs/events · by · when)
  - **archive**: every generated report is retained — append-only, no delete —
    listed newest-first, click to load any past report inline

Canvas state (circle positions, tray open/closed, view toggle) persists in
`localStorage` with a deterministic default fallback; the server never stores
layout.

Run: `npm install && npm run dev` (or `npm run build && npm run start`),
API base via `NEXT_PUBLIC_API_BASE` (default `http://localhost:8100`).
