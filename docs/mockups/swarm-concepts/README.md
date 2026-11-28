# Swarm Concepts — blank-state redesign of the data-flow surface

> Status: **concept exploration** (2026-11-24) · session `V3Gb9#FegMIwjmvP`
> Supersedes nothing yet — this is a from-scratch look at how work that flows
> into Dokkaebi could be seen, instead of the current board + left-rail tree.

## What we have today (the thing we're replacing)

- A flat board of [Variant-C job cards](../workflow-job-cards.md)
- A left-rail folder tree (project → jobs, linked sessions indented) — [project folders](../project-folders.md)
- Project assignment is a *sidebar move action*; the graph of relationships
  (session → job → handoff → next agent) is only visible in prose on the card

The new idea (user-directed): **a spatial swarm surface** — jobs and sessions
are cards/nodes on a canvas; **projects are circles**; you *drag a card and
link it to a circle*. Three distinct directions below, same underlying entities
(job · MCP session · handoff · project · agent).

## The three concepts

### A — Swarm Canvas (`concept-a-swarm-canvas.html`)
**ComfyUI-style node graph.** Free-form dark canvas, dot grid, nodes with
typed ports, bezier edges. Project = glowing **orb** you drop cards onto
(dashed target ring while dragging). Edges carry meaning:
`session → job` (via), `job → handoff → job` (resume chain), `job ↔ orb`
(membership). Inspector on the right for the selected node. Power-user mode:
explicit, editable, every relationship visible as a wire.

### B — Flow Lanes (`concept-b-flow-lanes.html`)
**Figma-style flow editor.** Light canvas, left *work tray* (unsorted cards +
project list), project = large **circle frame** whose cards auto-arrange in a
grid when you drop them in (snap lines + drop slot, selection handles).
Cross-circle connectors for handoff chains. Feels like an editing surface:
calm, structured, WYSIWYG containment — the circle literally grows with work.

### C — Orbit (`concept-c-orbit.html`)
**Ambient swarm telemetry.** Deep-space canvas, projects as glowing **orbs**
with elliptical rings; jobs = satellites on the rings, sessions = sparks,
handoffs = comet trails, unlinked work = the **void band** at the bottom you
drag out of. This is the "at a glance" mode: activity, momentum, and
atmosphere over precise editing. (The view switcher chip shows Orbit/Graph/
Board as modes of one surface.)

## How to view

Open the HTML files in any browser (self-contained, no deps):

```
docs/mockups/swarm-concepts/concept-a-swarm-canvas.html
docs/mockups/swarm-concepts/concept-b-flow-lanes.html
docs/mockups/swarm-concepts/concept-c-orbit.html
```

PNG snapshots alongside for quick comparison.

## Open questions (to decide before any implementation)

1. **Circle semantics — containment or hub?** Drop *inside* (B) vs. *linked by
   edge* (A) vs. *orbiting* (C)? Or a mix (drop inside AND a visible link
   edge)? This decides the core data operation: `job.project = X` (single
   owner) vs. a `job ↔ project` many-to-many link.
2. **What is a node?** Today: job + session + project + handoff. Should **agent
   identity** be a first-class node (e.g., an agent cluster its jobs around),
   and should **code review** (propose/approve) and **artifacts** (diffs,
   context.md) be droppable nodes too?
3. **One canvas or modes?** C's chip (Orbit/Graph/Board) suggests the same data
   rendered three ways. Which concept is the *default* landing view?
4. **Scale.** 10 jobs or 1,000? This decides auto-arrange vs. free placement,
   zoom/minimap, clustering, and whether C stays an overview-only mode.
5. **Does the canvas persist?** Is layout a per-user saved state (like a
   Figma file — "swarm.dok") or recomputed from data every load?
6. **Live behavior.** Pulses/streams on active jobs (all three show some).
   How far do we take it — animated edge flow, orbital motion, cost/token
   tickers?
7. **Replace or add?** Retire the current board + sidebar, or keep the board
   as the dense "list" mode (C's `Board` chip)?
8. **Platform.** This is the Next.js web dashboard today. Same surface, or is
   there a desktop-app ambition where the canvas can be even richer?

## Data model notes (for when we go real)

- `jobs.project` (single string, migration 0006) would need to become either
  **many-to-many `job_projects`** (concept A/C semantics) or stay single-owner
  (concept B semantics).
- Layout state would be a new table: `canvas_nodes (job|session|project, x, y,
  z, pinned)` + `canvas_links (src, dst, kind)` — append-only log stays the
  source of truth; the canvas is a *view* with user-arrangement on top.
- Edges are already derivable today: `mcp_sessions.first_job_id`, handoff chain
  (`context_snapshots` versions), `jobs.agent_id`.

---

## Implementation (2026-11-24, session `V3Gb9#FegMIwjmvP`)

The user picked **Concept A as the foundation + Concept B's circles/tray** and
answered the eight open questions. The mashup is now **live in the web app**:

- `web/components/swarm/SwarmView.tsx` — the swarm surface
- `web/lib/swarm.ts` — persisted layout state + deterministic default layout
- `web/app/page.tsx` — top-right **swarm | board** toggle (swarm is the
  default view; the toggle choice is persisted)
- `web/components/AppShell.tsx` — owns the view pref (lifted from the page):
  the **containers rail is hidden** on the board page while in swarm mode,
  because the swarm's own unsorted tray replaces it

### What it does (per the design answers)

| # | Answer | Implementation |
|---|--------|----------------|
| 1 | cards go **into** the sphere, compact (title + work type); select → in-depth popup | chips inside circles show work-type icon + title + status dot only; clicking pops `JobPopup` — status/work-type/handoff badges, outcome line, agent + provider, user, project, repo@branch, created, duration, tokens, cost, canonical facts, the recording MCP session, **open full job page →**, and a move-to-project select |
| 2 | circles = project folders; unsorted live in the left tray; drag card → drop on circle = assign | tray lists `folder === "Unsorted"` jobs (draggable); circles are drop targets calling the existing `POST /jobs/{id}/move` (same endpoint as the sidebar rail); chips between circles are re-droppable; a dashed **"new project"** circle accepts a drop and names the new project |
| 3 | swarm is the default view | default `view = "swarm"` |
| 4 | shared projects get a distinct trait (experiment) | **preview toggle** in the tray footer: double ring + conic-gradient edge + `⇄ shared` chip on the selected (or first) circle; real signal will be a future share flag |
| 5 | state saved, but a default must always regenerate | `lib/swarm.ts`: layout saved to `localStorage` (`dokkaebi_swarm_v1`); any corrupt/missing save → deterministic default recomputed from the sorted folder list; circle radius always derives from live job count (self-healing); **reset layout** button restores defaults |
| 6 | selection = light changes only | selected circle: brighter border + soft halo; selected chip: cyan border + glow. Nothing else moves — see feedback round below for the focus-shift refinement |
| 7 | top-right toggle swarm ↔ board | segmented control in the shared header, persisted |

### Verified end-to-end (headless, real data, `bionic` workspace)

- swarm renders: 3 project circles (Dokkaebi · 2, Dokkaebi DEV · 3, Total BS · 2),
  1 unsorted tray card, new-project circle, toggle, reset, shared-preview
- chip → popup: full job detail incl. `recorded via lmstudio-mcp-server-session
  11 calls #dfe3253e` and the move-to select
- popup move: `Total BS → Dokkaebi DEV → Total BS` round-trip via the real
  `moveJob` API (data restored)
- board toggle: original board intact (stats strip, chat sessions, filters)
- `tsc --noEmit` clean; production build clean

### Feedback round 1 (2026-11-24, same session)

Three issues from the user's first hands-on pass, all fixed:

| # | Feedback | Fix |
|---|----------|-----|
| 1 | hard to move circles — the grab area was too small | the drag handle + drop target moved from the thin disk to the **whole circle wrapper** (2r×2r box: disc, label, and margin all grab; the label now drags too — click still selects). The disk is visual-only; chips keep their own stop-propagation. **Root cause found while verifying:** circles grow with job count, so a saved center could leave a now-larger circle's label clipped above the canvas (verified via `elementFromPoint` — the click was hitting the header bar). Fix: `clampPos()` in `lib/swarm.ts` keeps every circle center inside the canvas for its current radius, so label + drag area are always in view |
| 2 | the left **containers** rail should not be on the swarm view | `view` state lifted into `AppShell`; the rail is hidden on `/` while `view === "swarm"` (the swarm tray replaces it). Board mode and every other page (job detail, admin, sql) keep the rail |
| 3 | selecting a project circle should shift focus to it and make cards easier to select | selected circle: `scale(1.06)` + z-index forward; the other circles dim (`opacity .55` + slight desaturation); chips inside the focused circle grow roomier (bigger padding/hit area, brighter edge, larger text); **the canvas auto-scrolls the selected circle to the center** of the visible area, so focus is always reachable |

All three verified headless after rebuild (rail absent in swarm / present in
board; label-area pointer-down moves the circle without opening the popup;
focused circle reports `scale(1.06)` + dimmed siblings + `py-9px` chips).

### Live streaming edges (2026-11-24, same session)

> “I do like this as well, 'live streaming edges between circles while jobs
> are active.' add this.” — the Concept-A flavor that the mashup had dropped
> (open question #6: *animated edge flow*), now in.

Semantics — driven entirely by **real job status** (no data mutation, no
synthetic state):

- **Live circle** = a project circle holding at least one job with status
  `active` or `handoff` (handoff = work in flight). A live circle gets a
  companion treatment: an **orbiting comet** (7px cyan dot on a 4.2s ring), a
  **breathing cyan glow** (2.6s), and a pulsing **`● live` chip** in its label.
- **Streaming edge** = a pair of live circles. Every pair of live circles is
  linked by a bezier arc (trimmed 12px off each rim, bowed up to 56px) with:
  a faint base stroke, an animated **gradient dash** (cyan→violet→cyan,
  2.8s), and **two traveling packets** (SMIL `animateMotion`, opposite
  directions). No JS animation loop — CSS keyframes + SMIL only.
- **Focus interaction**: selecting another circle dims every edge that does
  not touch it (`opacity 0.22` vs `0.95`), matching the light-touch rule.
- **Tray is not part of the graph** (v1 scope) — unsorted work is “not yet in
  the swarm”, so it has no edges.

Why pairs and not job→job wires? The data model has no cross-job links
(handoff chains are per-job `ContextSnapshot` versions, not edges between
jobs), so an edge network would be invented. The pair rule reads as ambient
“the swarm is awake” telemetry — exactly the user's ask. When work starts
or stops the edges appear/disappear live (job status flows over the app's
existing socket refresh).

Implementation: `SwarmView.tsx` (`edgePath`, `liveCircles`, `livePairs`,
SVG stream layer, comet/glow/chip) + `globals.css` (`swarmStreamDash`,
`swarmOrbit`, `swarmBreathe` keyframes).

### Tray feeding edge (2026-11-24, same session)

> “go ahead and make the change you suggested: light up the unsorted tray in
> the graph.” — the tray (Concept B) now participates in the graph (Concept A)
during the one action it's for: assigning work.

While a card is **lifted from the tray** (or from another circle) and **held
over a drop target**, an animated **feeding edge** streams from the source into
the target:

- **Tray → circle:** the edge leaves a small **port ring** on the canvas's left
  edge (where the tray sits) and arcs into the hovered circle's rim — work
  visibly flowing in from the tray. The **tray glows** (cyan inset ring + soft
  inner glow) for as long as a card is lifted from it.
- **Circle → circle:** reassigning a card between projects shows the same
  stream from the source circle's rim into the target's.
- The stream uses the same `swarmStream` gradient + dash, but a **single fast
  packet (1.4s)** to read as an *action* rather than ambient telemetry. It
  appears only while hovering a valid target (a circle or the new-project
dashed circle) and clears the moment the drag leaves the target or ends.

Implementation: `SwarmView.tsx` — `dragSource` state (`"__tray__"` or circle
name) set in `cardDragStart`, cleared by a global `dragend` listener; `pointFor()`
resolves the tray port / circle / `__new__` origin; the `feed` edge renders in
the canvas SVG while `dragSource` + `dropHover` are both set and differ; the
tray `<aside>` gains a cyan inset glow while `dragSource === "__tray__"`.

### Collapsible tray (2026-11-24, same session)

> “make the unsorted pane collapsible so there is more screenspace on the
> swarm-board” — the tray folds to a thin rail so the swarm owns the screen.

- **Collapsed rail (44px):** a `←` expand button, a **count badge** (unsorted
card count; cyan when > 0), and a vertical **“Unsorted”** label
(`writing-mode: vertical-rl`). Cards are hidden while collapsed — expand to
drag.
- **Open (240px):** the usual tray, with a `→` collapse button in its header.
- **Persisted** in the existing `dokkaebi_swarm_v1` localStorage save
(`trayOpen`). Default is **open**, so existing users aren't surprised;
corrupt/missing values fall back to open.
- 200ms width transition; the tray stays out of the live-edge graph
(feeding-edge only, per the approved scope).

Verified headless **17/17**: default open → collapse (44px rail, cards hidden,
canvas 1313px → 1509px) → expand → **still collapsed after reload**.

### Known rough edges (experimental by design)

- **Hydration warning (React #418)**: pre-existing app pattern — the server
  renders the login screen (it can't read the token), the client with a token
  renders the app; React recovers with a full client render. Noisy in console,
  not user-visible.
- HTML5 drag & drop is the assignment path; the popup's move-to select and the
  sidebar rail remain the fallbacks.
- Circle positions are per-browser (localStorage), not yet shared across
  devices/users — a `canvas_layout` table is the natural next step when the
  surface graduates.

### Deploy note (this machine)

The dashboard runs as the **standalone build** (`node web/.next/standalone/server.js`).

**Stop the running server BEFORE `next build`** — it holds open file handles in
`.next/standalone`, and the build blocks indefinitely on them (observed:
~8 min hang, finished seconds after killing the server).

`next build` also wipes `.next`, so after any rebuild re-run:

```bash
cd web
mkdir -p .next/standalone/.next
cp -r .next/static .next/standalone/.next/static
cp -r public .next/standalone/public
```

and start with `HOSTNAME=127.0.0.1 PORT=3000` (Windows sets `HOSTNAME` to the
machine name otherwise, which binds the wrong interface).
