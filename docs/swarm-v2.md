# Swarm v2 — expand / merge / archive · mutual-swarm · board scalability

**Status:** DELIVERED (2026-11-25) — all 8 phases green; mock approved as the behavioral spec ("The mockup as it is now is good and ready to be deployed in the real dokkeabi").
**Baseline:** Project-Swarm v1 delivered 2026-11-25 ([project-swarm.md](project-swarm.md), all 7 phases green).
**Approved spec:** interactive mockup [`docs/mockups/swarm-v2/`](mockups/swarm-v2/README.md).
**Session:** `7PD2z#vC7GVEQ6TK` · job `4b795f3a-71ea-49fd-ac52-b949c3f6b09e`.

---

## 1. What v1 gives us today (the ground truth this builds on)

| Area | v1 state |
|---|---|
| Data | `jobs.project` = **single** assignment string (`project \|\| repo \|\| "Unsorted"`); `projects` (goal + append-only goal_history, work-type filter, members); `project_summaries` (level × window presets `1h\|1d\|1w\|1q`, append-only, no delete) |
| Canvas | fixed logical world 1520×980 (scrollable), circles absolutely positioned, localStorage layout + deterministic 3-column default, radius 132–236px by job count, **no zoom, no collision handling** |
| Circle | label + `⤢ open` + chips (compact job rows) + pips + shared ring + live comet; live circles get animated streaming edges |
| Open | `⤢ open` → centered SwarmCard window: goal + history, work types, time lens, job list, reports panel (4 levels × preset windows, archive) |
| Create | dashed `＋` circle at the **tail of the grid** (not pinned), name + optional goal + work types |
| Tray | unsorted jobs, left rail, collapsible, persisted |

## 2. Requirements → design

### R1 — “open” becomes EXPAND (board-level card review)

Clicking **open** on a project bubble enters canvas state `expanded`:

- Every other circle fades to a ghost (≈7% opacity, non-interactive) — the board “clears” but positions are preserved, so collapsing restores exactly what was there.
- The expanded bubble stays in place as the **hub**.
- All jobs in the project render as **review cards** in an auto-flowing grid (right of the hub, or left if the hub sits in the right half), each connected to the hub by a bezier line in the same visual language as the streaming edges.
- Card content (the “line showing it connected to the bubble” is the connector): work-type chip · title · status · agent · updated · one-line outcome/headline · cost · `⚠ outside filter` flag when the job's type is not in the project's allow-list.
- Card click → the existing JobPopup (full detail + move-to-project) — no new detail surface.
- Cards stay **draggable** onto ghost circles to re-file from the review state (Q9 — recommended yes).
- Exit: `Esc`, canvas backdrop click, or the card panel's **collapse** button → instant restore of the board.

The v1 “open window” (goal + reports + members) is **not** removed — it becomes the bubble's **details** action (shown while the bubble is selected, per R1a).

### R1a — bubble interaction (revised 2026-11-25)

- **Clicking a bubble opens it** (selects + expands, R1) — the separate `open` button is removed.
- **Open framing (2026-11-27):** the swarm-card opens **next to the clicked circle** — panel 48px off the hub edge, side chosen from the hub's **free screen side** (not the world half), bubble anchored near where it was clicked; other side if the panel can't fit, legacy union-centering only as a visibility fallback. Supersedes the old "hub+panel centered on screen" contract (`lib/swarm.ts` `frameOpen` → `cardLayout(..., side)`).
- The action buttons — **details · report · merge · mark delivered** (projects) **· archive** — are **only shown while the bubble is selected/highlighted** (i.e. while it's the open hub); unselected circles stay clean (label + count + chips only).
- Esc / backdrop click closes and deselects.

### R1b — bubble context menu (new actions)

**Archive project** — confirm dialog (“leaves the active swarm; N jobs stay filed where they are; goal, history, reports preserved; restorable”) → `POST /projects/{name}/archive` → the circle animates off the active board and appears on the **Archive board**:

- Archive board = the same canvas surface (drag, expand, details all work), circles rendered dimmed with an `archived` badge, an **Unarchive** button, and — when it got there via merge — a lineage row: `merged into “B” by bionic · 2026-11-25 · [undo merge]`.
- **Board switcher (locked, 2026-11-25): three states** — `[Active swarms | Delivered swarms | Archived swarms]` top-right, beside the existing swarm/board toggle; the left rail stays dedicated to Unsorted.
- **Delivered swarms (new state):** projects moved there **only by a human** — `mark delivered` is an action on the bubble (same human-only surface as goals; no agent-facing endpoint). Delivered is a closed state: not a merge target; `restore to active` reopens it. Delivered applies to projects (mutual buckets stay active or archived).
- Accountability: `archived_by/at` recorded; archived projects are excluded from `GET /folders`-derived circles and from the active board, included in `GET /projects` with an `archived` flag.

**Merge project** — full flow:

1. Entry — **either** of: `merge` → the bubble enters **merge mode** (amber pulsing ring, hint bar “drag “A” onto another project — Esc to cancel”); **or** simply dragging any bubble directly on top of another **same-kind, active** bubble — **except while a swarm-card is open (2026-11-27): in the card-open view a move is a move, the merge dialog is suppressed, and the separation pass resolves the overlap.** Valid drop targets light up: other active circles of the same kind (project→project; mutual→mutual per 3a). Dropping off-target (or cancelling the dialog) leaves the bubble where it was dropped, with the separation pass resolving overlap.
2. Drop → **confirm dialog**: “Merge “A” (3 jobs) into “B”? “A” will be archived with a `merged into B` record. You can undo.”
3. Confirm → every job in A re-assigned to B (sequential `moveJob`, per-job result shown in the dialog), A archived with `merged_into = B` (who/when logged).
4. **Undo**: toast with `UNDO` (60 s) **and** a persistent `undo merge` row on A's archive card (superseded only by A's next merge). Undo = replay the job list back to A + unarchive A. (Q6 — recommended.)
5. Server-side record: `projects.merged_into / merged_at / merged_by` — the archive card shows it; no server “undo” endpoint needed in v2 (undo is a documented re-move sequence), the record stays for audit.

**Create project report** — opens the reports surface (existing feature) extended per R1c.

### R1c — custom date ranges + export (extends summarize)

- **Ranges:** presets `1h / 1d / 1w / 1q` **plus** `custom` — from/to date-time pickers (min span 1 min, max 2 years, `to ≤ now`). Server: `SummarizeRequest` gains optional `range_from`, `range_to` (ISO). If present, scope = `updated_at ∈ [from, to]` and the row stores `window="custom"` + both bounds; meta list + report header show the resolved range. Preset path unchanged (existing reports remain valid).
- **Export:** every report — generated or archived — gets an export row: `⬇ .md` (markdown file), `⬇ .json` (meta + markdown + scope), `🖨 print` (print-styled view → browser “save as PDF”). All client-side blob downloads; zero server cost. (Q7 — recommended set.)
- Archive semantics unchanged: append-only, no delete, accountability header (level · range · model · jobs/events · by · when).

### R2 — goal is required

- **Create:** goal required — UI disables submit until set; server `400 goal required`.
- **Edit:** goal may be **replaced**, never cleared — blank goal in PATCH → `400 goal cannot be cleared — set a replacement` (goal_history keeps every state, who/when, as today).
- **Grandfathering:** the three existing no-goal projects (Dokkaebi DEV, SWARM OVERWHELMING, Total BS) are untouched; the details window keeps its “set a goal” nudge for them. (Q5 — recommended.)

### R3 — mutual-swarm (new container type) — **per user clarification 2026-11-25, locked**

- **Type:** `projects.kind ∈ { "project" (default), "mutual" }`; UI label “mutual-swarm”. Created via the same form + a kind toggle. **A mutual-swarm is a job bucket — it has NO goal** (R2's required-goal applies to projects only; the create form omits the goal field for mutuals).
- **Semantics (bucket + share links):**
  - A mutual is a **home** like any other circle: a job *placed in it* lives there (`jobs.project` = the mutual's name). It holds the shared work a team wants reusable across bubbles.
  - A job **in the bucket** can be **shared** to project bubbles: the job *stays in the bucket* and a link is created — the bubble “uses” the job. One job can be shared with any number of bubbles. `job_links(job_id, project_id, linked_by, linked_at)`, unique per pair, target must be a **project** (the using side).
  - **Share-or-move prompt (the core flow):** dragging a bucket job onto a project bubble always asks: **Share with “P”** (home stays in the bucket, link created) or **Move to “P”** (job leaves the bucket, home = P).
  - **Move breaks links (with warning):** moving a job that is already shared with other bubbles lists every bubble that uses it **and renders their link lines highlighted** in the confirm dialog; confirming removes all links. This is the accountability surface for shared work.
  - **Lines:** drawn between a mutual and each project it shares a bucket-job with — faint at rest, bright when the mutual (or a using project) is selected/expanded; the warning dialog lights them too.
  - **Drag rules:** tray/project → mutual = plain placement into the bucket. Shared job (visible in a bubble) → its bucket = un-share (link removed, job stays in bucket). Shared job → another bubble = share-or-move again. Bucket job → bubble = share-or-move (above).
  - **Merge:** mutual → mutual only (bucket jobs re-homed + links preserved — links point at the job, not the bucket). Project → mutual: not allowed (Q2, confirmed). Delivered/archived circles are never merge targets.
- **Visuals (locked):** a **box with rounded (circular) edges** in a **lighter purple** (violet-400 class) + `⇌` badge — distinct from the project circle without changing the circle language.

### R4 — board scalability

**4a — zoom + filters (at-a-glance → drill-down):**

- Viewport transform: zoom `0.25–3.0` (wheel at cursor, `+ / − / fit / 100%` controls bottom-right). **fit** = bounding box of visible circles + 8% margin. Pan = drag empty canvas (or space-drag). The world grows with content instead of a fixed 1520×980 box.
- At low zoom the surface reads at a glance: name + job count + live dot per circle. Drill-down is the existing ladder: select → expand (R1) → card → job popup → job page.
- Filters (chip row in the header): `[ All | Projects | Mutuals ]` · `[ All | Live | Idle ]` · name search. Excluded circles ghost to 5% — layout is preserved, nothing reflows, so a filter never destroys the user's arrangement. The `＋` zone and the tray are exempt.

**4b — collision (Q8 — recommended approach, demoed in the mock):**

- **Keep free placement (user intent wins) + a separation pass:** on drop, on load, and whenever a circle grows (jobs added), run iterative pairwise push-apart (24 px padding, ≤ 30 iterations, deterministic order by name) so bubbles slide gracefully out of the way and settle non-overlapping.
- The pass treats the pinned `＋` zone (4c) as a static obstacle and clamps circles into the world.
- Bonus: an **auto-arrange** button (one click → phyllotaxis/force-settle layout) for a tidy organic arrangement when the board gets wild.
- Alternative considered: make the deterministic packing the *default* layout (no free placement). Not recommended — it fights the spatial feel; the separation pass + auto-arrange covers both needs.

**4c — new-project button (revised 2026-11-25):**

- The `＋ new project` circle is **attached to a corner of the screen** — a viewport-anchored element (fixed to a canvas corner, does not pan/zoom with the world). **Default corner: top-left**; a 📌 control on the button opens a corner picker (TL / TR / BL / BR) and the choice is persisted per user. Otherwise unchanged: same dashed circle, click to create, drop a card to create-and-file. Being screen-attached, it can't overlap circles by construction (the old out-of-bounds zone logic is retired).

## 3. Data-model & API deltas (summary — full detail at build time)

```
projects          + kind ("project"|"mutual")
                  + delivered (bool), delivered_by, delivered_at   (human-only, projects)
                  + archived (bool), archived_by, archived_at
                  + merged_into (name), merged_at, merged_by
job_links (new)   job_id, project_id (target kind=project — the using side), linked_by, linked_at,
                  UNIQUE(job_id, project_id); job's home stays the mutual bucket
project_summaries + range_from, range_to  (nullable; window="custom" when set)

API  POST   /projects/{name}/archive            POST   /projects/{name}/unarchive
     POST   /projects/{name}/deliver            POST   /projects/{name}/restore
     POST   /jobs/{id}/links/{name}             DELETE /jobs/{id}/links/{name}
     GET    /projects/{name}  += kind, archived, merged_*, linked_jobs (mutuals)
     POST   /projects/{name}/summarize  += range_from?, range_to?
     create: goal required (400)                PATCH: goal blank → 400 (replace, never clear)
     GET    /projects  += archived flag (active board filters it)
```

Client: `lib/api.ts` types/calls · `lib/swarm.ts` (zoom/pan state, separation pass, pinned zone, auto-arrange) · `SwarmView` v2 (expand mode, bubble menu, filters, zoom, merge mode) · new: `MutualShape` rendering, Archive board view, ReportPanel (ranges + export) · `globals.css` (hexagon, merge ring, ghost/expand transitions).

## 4. Build order (proposed — starts after approval)

| Phase | Scope | Gate | Status |
|---|---|---|---|
| **P1** | schema (`kind`, archive/merge lineage, `job_links`, summary ranges) + API (archive/unarchive, links, custom ranges, goal rules) + API contract tests | API suite green | ✅ DONE — `phase7_v2_api_test.py` **120/120** |
| **P2** | `lib/api.ts` client + types + smoke | client suite green | ✅ DONE — `phase8_client_smoke.ts` **36/36** |
| **P3** | board core v2: zoom/pan, separation pass, pinned `＋`, filters, auto-arrange (regression on existing drag/drop/tray flows) | UI suite green | ✅ DONE — phase9 render/zoom/search/filter/tray sections green |
| **P4** | expand mode + connector lines + bubble menu (`open/details/report/archive/merge`) + details window | UI suite green | ✅ DONE — click-to-open, connectors, action buttons, details, view-restore green |
| **P5** | archive board + placement (per Q3) + merge flow (mode, confirm, lineage, undo) | UI suite green | ✅ DONE — merge dialog → confirm → API lineage → undo green; archive/restore/delete green |
| **P6** | mutual-swarm: shape, link DnD, link lines, mutual expand, mutual merge | UI suite green | ✅ DONE — bucket circle, `⇌` share wire with count, share-or-move + move-breaks-links dialogs green |
| **P7** | report panel: custom ranges + export (.md/.json/print) + archived-range display | UI suite green | ✅ DONE — generate + markdown render + .md/.json/print export rows green |
| **P8** | docs (this doc → delivered, per-phase status) + full regression in order + deploy verify + job_complete | all suites green, :3000/:8100 verified | ✅ DONE — see §6 delivery log |

Test strategy stays the same as v1: suites are the source of truth for the demo state (idempotent, self-cleaning, ordered); canonical demo projects are rebuilt by the suites, including new mutual-swarm + archived/merged examples.

## 5. Delivery log (2026-11-25)

| Suite | Scope | Result |
|---|---|---|
| `phase7_v2_api_test.py` | P1 API contract (archive/restore/delete gate, deliver/undeliver, links, custom ranges, goal rules) | **120/120 PASS** |
| `phase8_client_smoke.ts` | P2 client lib (api.ts + swarm.ts math: zoomAt/fitOpen/cardLayout) | **36/36 PASS** |
| `phase9_swarm_v2_ui_test.cjs` | P3–P7 UI over CDP (render, select, open/close+restore, mutual wire, merge+undo, deliver/undeliver(reason), report, zoom, search, cleanup) | **34/34 PASS** |

**Deploy:** `next build` (production, `output: "standalone"`) → copy `.next/static` → `.next/standalone/.next/static` + `public` → `.next/standalone/public` → run `node .next/standalone/server.js` with `HOSTNAME=127.0.0.1 PORT=3000` (HOSTNAME required or it binds IPv6-only and curl fails). API: `.venv/Scripts/python.exe -m server.main` on :8100.

**Naming clarification (implementation):** the design's "unarchive/restore" endpoint is a single route — `POST /projects/{name}/restore` — used for both un-archive (back to Active) and undeliver (back to Active, reason required + recorded). `DELETE /projects/{name}` stays gated behind the archived state (409 otherwise).

**Defensive fix shipped in the delivery build:** all drag handlers in `SwarmView.tsx` guard `e.dataTransfer` (non-null `getData`/`setData`/`dropEffect`) — synthetic/cancelled DnD can carry a null dataTransfer.

**Known issue resolved:** a hung `next dev -p 3001` (left over from an earlier session) owned `web/.next` and clobbered the production standalone artifacts, causing 400s on `/_next/static/*` and the app stuck at the SSR `loading…` placeholder. Remediation: kill dev processes, clean `rm -rf .next`, rebuild, re-copy statics, restart. **Do not run `next dev` while the standalone build is the deploy target.**

**Hydration:** the mount-gate in `AppShell.tsx`/`page.tsx` (render neutral placeholder until mounted, then `token() ? app : <Login/>`) eliminated the SSR/client split; phase9 reports **zero JS exceptions** on load in the delivery build.

**State after delivery:** 5 canonical projects (Dokkaebi DEV, SWARM OVERWHELMING, Swarm Test Project, Total BS, test) · 16 jobs · all test artifacts cleaned (one orphaned phase8 smoke job removed from `dokkaebi.db` — no job-delete endpoint exists, so such artifacts must be removed at the DB level or via a future `DELETE /jobs/{id}` route).

### 5a. Visual parity pass vs the approved mockup (2026-11-25)

User: *“the delivered product is massively different than what the mockup was… get the live version closer to this”* (`docs/mockups/swarm-v2/index.html` = the spec).

**Method:** headless CDP computed-style + structure probe of the same UI parts in both mock and live (scratchpad `parity_probe.cjs`, `parity_open_probe.cjs`), diffed field-by-field; screenshots captured (`swarm_shots/parity_*.png`).

**Found & fixed this pass:**

1. **Layout overflow (biggest gap):** `SwarmView` root was `h-screen` *inside* the app header (73px) + `<main class="px-4 pb-16">`, so the whole canvas shifted ~90px down — `#zoomctl`/legend rendered **below the viewport** (measured y=1024 at a 1000px fold; mock: y=950) and the board lost 16px side gutters. Fix: `page.tsx` now wraps the swarm mode in a full-height flex column (header + `min-h-0 flex-1`), `SwarmView` root is `h-full min-h-0`. Verified: zoomctl at y=951, header full-bleed x=0.
2. **Solid circle skins per state** (project `#3f3f46` + radial inner, mutual solid-violet rounded box, selected cyan, delivered `#3f6249`, archived desaturated, merge amber + pulse, dropHot cyan ring) — mock values.
3. **Drag ghost/dim model:** ghosts at 0.07 rest opacity, 0.6 + cyan ring while a job drags (drop candidates); job cards dim to 0.3 while hovering a target instead of dimming all circles.
4. **Feed line** (screen-space dashed line + “⇌ share or move?” / “file” label) while dragging a job onto a circle.
5. **Tray cards = mock `cardMini`**: type · status dot · title · outcome (2-line clamp) · agent · updated · N events · $cost.
6. **Review cards = mock `revCard`**: agent·model | repo, created · updated · N events · ⇌ shared ×N, footer `tok→tok · $ · job·id — hint`, shared-in / `⇌ snapshot — copied from mutual-swarm “… ” at delivery` / re-file hints; `copied_from` surfaced via a new additive `Job.copied_from` field (`core/views.py` → `web/lib/api.ts`).
7. **Chip provenance:** shared-in violet border + `⇌ <home>`; from-mutual dashed violet + `⇌ from <name>`; mutual bucket jobs show `⇌ N links`.
8. **Move-breaks-links warning:** red 3px wires (bucket × each consumer) lit behind the dialog; **merge mode** lists valid drop targets in the hint bar; drag-cancel restores the pre-drag view; zoomctl gained a `1:1` button; seg labels now “Active/Delivered/Archived swarms (n)”.

**Word-level parity (open state):** panel sub-line `N job(s)` → proper pluralization + “in this project (shared-in jobs marked ⇌)”; no-goal line → “no goal — goal is required for new projects (v2)”; mutual line → “no goal (bucket by design) … project bubble”; type icons aligned to the mock (`writing ✎`, `data ▤` in `web/lib/workflows.ts`); circle name weight 500→600 (mock 650).

**Verified:** `tsc --noEmit` clean · phase9 **34/34** (board-switcher selectors updated in lockstep to the new seg labels; job-count expectation 16→17 — the 17th job is this session’s own Dokkaebi job) · computed-style probe: header/seg/chips/search/circles/tray/zoomctl/legend/plus all within a few px of mock values, zoomctl back above the fold · open-state probe: panel + 3 review cards, goal line and hints verbatim-matched.

### 5b. Regression debug — 5 reported issues vs the mock spec (2026-11-25)

User: *“massively regression test and compare to the mockup why this behavior is happening, the mockup was almost perfect and be direct if there is issues in the mockup that cannot translate to the live version.”* The mock (`docs/mockups/swarm-v2/index.html`) is the behavioral spec.

**Method:** the same user sequence (zoom 4× → open bubble → hit-test cards → move open hub → wait → Escape-close) driven through headless CDP against **both** mock and live in one pass (`scratchpad: repro5b.cjs`), diffing SVG element counts, card hit-tests, and chrome geometry per step.

**Root causes & fixes (all in `web/components/swarm/SwarmView.tsx`):**

1. **I2 — job cards below the top row un-draggable.** *Root cause:* circles carry explicit `zIndex` (10/30/40) but the expand **panel had no z-index** — z-index beats DOM order, so a ghost circle overlapping the panel painted above it and its `inset-[3px]` skin div ate `elementFromPoint` hits on cards 2–3 (proven by hit-test probe). The mock is immune because its circles have no z-index and the panel comes later in the DOM. *Fix:* `z-50` on the panel div (above the max circle z of 40, below the fixed overlays at z-60). Verified: all 3 cards hit-test their own content, `draggable:true`.
2. **I3/I5 — connector lines not removed on close; moving an open hub duplicates them (“100s of lines”).** *Root cause (the subtle one):* **duplicate React keys.** `cardLayout` places cards in a 2-column grid where every card in the same column has an *identical* `x`; `wires()` keyed connectors `key={"c" + cj.x}` → two connectors shared one key. React’s keyed-list reconciliation keeps a `key→fiber` map (the duplicate overwrites itself) and its deletion pass iterates that map — so on any key churn (moving the hub changes every connector’s key) exactly one old connector is never removed: an **orphan DOM node** React can no longer see, which survives close forever. Counts tell the story: 0 → 6 (open) → **8** (after move) → **2** (after close, one full orphan connector). The mock never hits this because `render()` rebuilds `svg.innerHTML` from scratch. *Fix:* index-based keys (`key={"c" + ci}`) — unique and stable while open. Verified: 0 → 6 → **6** → **6** → **0**, matching the mock’s delta pattern (5→11→11→5) exactly.
3. **I4 — “zooming scales the entire UI, not just the board.”** *Root cause (a real mock→live translation gap):* the mock’s wheel listener is `passive:false` + `preventDefault()`, which **also cancels the browser’s Ctrl+wheel page-zoom**. React attaches `onWheel` as a *passive* listener at the root, where `preventDefault` is a no-op — so Ctrl+wheel browser-zoomed the whole app **on top of** the board zoom. *Fix:* a native non-passive wheel listener on the canvas (`{passive:false}` + `preventDefault`), with the mock’s exact pass-through guards (`#zoomctl`, `#legend` added an id). Verified by probe: plain wheel `prevented:true` + board zooms; **Ctrl+wheel `prevented:true`** (no more whole-page scaling) + board still zooms; wheel over zoom controls passes through; header height constant through all steps.
4. **I1 — “zoom in and bubbles go out of bounds.”** *Finding (be direct, as asked):* **not a live bug and not a mock defect — inherent free-zoom behavior, identical mechanics in the mock.** Zoom is a free 0.25×–3× transform in both (same `zoomAt` math, same cursor anchor, same clamp). Whether a circle is off-canvas at a given zoom depends only on the circle spread: the mock’s compact 4-circle seed cluster stays in view; the live 6-circle layout is wider, so at high zoom 2 of 6 circles are off-canvas (measured). Circles themselves can never leave the world (drag clamped to `WORLD` bounds). Options offered to user: (a) accept + `fit`/`1:1` one click away [default], (b) lower `ZOOM_MAX` (3 → 2), (c) gentler wheel step (1.12 → 1.06), (d) auto-fit safety net when every circle leaves the viewport. **Awaiting user pick — not changed unilaterally.**

**Verification:** `tsc --noEmit` clean · rebuild + standalone redeploy (no `next dev`) · `repro5b.cjs` mock-vs-live: I2 hit-tests all self · I3/I5 counts 0→6→6→6→0 (mock 5→11→11→11→5) · I4 chrome fixed (header 73px, zoomctl 273px unchanged through 4× zoom) · Ctrl+wheel probe `prevented:true` · phase9 **34/34** (two stale data expectations corrected to the current canonical state: 6 active projects incl. `swarm-v2`; 18 jobs incl. both session jobs `f93d1cb5` + `d3e7a921`) · zero page JS exceptions in every run.

### 5c. Zoom bounds — “in the mockup, when you zoom in, this doesn’t happen” (2026-11-25)

User follow-up to I1 (screenshot: open bubble clipped at the top-right after zoom-in): *“Zooming is still an issue. The behavior in the mockup is when zoom in the board, this doesn’t happen. review.”* — i.e. **match the mock**.

**Root causes (verified empirically via headless CDP):**

1. **Live content overflowed the canvas even at rest.** Live content bbox 935×1054 vs canvas 1331×740 → 346px clipped at the bottom *before any zoom*. Cause: the fit-on-load effect was keyed on `[mounted]`, which raced the async project fetch → `doFit()` no-op’d → board stuck at 100% zoom.
2. **No pan/zoom clamping in either app.** The mock only *felt* contained because its compact seed content fits its canvas; the zoom math was otherwise identical (anchor-zoom 0.25–3). Zoom-in drift is anchor-driven: content not under the cursor moves out of view.

**Fixes (mock = spec = implementation, kept in lockstep):**

- `web/lib/swarm.ts`: new `ContentBounds` + `clampPanToContent(view, bounds, canvas)` — **Figma-style clamp**: content < canvas → must sit fully inside (can’t be pushed off any edge); content > canvas → must cover the canvas (can’t scroll into dead space). Either way, zoom/pan can never push the bubbles out of the board.
- `web/components/swarm/SwarmView.tsx`: `contentBoundsRef` (all board circles **+ the open panel bbox**) and `openAnchorRef` (hub+panel union center, world coords) updated every render; a `setViewC` wrapper clamps **every** view change (all 12 `setView` call sites route through it); **fit-on-load race fix** (`fitDoneRef` + effect keyed on `[boardCircles, doFit]` — fits exactly once when the board first has circles); **open-bubble zoom anchor**: wheel zoom and −/＋ buttons anchor on the hub+panel center while a bubble is open (stays framed instead of cursor-anchored drift); 1:1 and pan-drag clamped.
- `docs/mockups/swarm-v2/index.html`: added the same `contentBounds()`/`clampPan()`; `setZoom` + pan `pointermove` now clamp; wheel anchors on hub+panel center when expanded.

**Verification:** `zoombounds.cjs` — LIVE at-rest now **76% zoom, 0 circles off-canvas** (was 100% with 346px clipped); zoom-in ×1–×5: open hub **and** panel `inView` at every step (the screenshot case). New regression gate `zoomregress.cjs` **11/11**: at-rest all circles in view · open hub+panel in view · hub+panel in view at every zoom step · pan to the extreme can’t push content out of the view (no dead-space scroll) · **mock and live agree on all four behaviors**. `phase9_swarm_v2_ui_test.cjs` **34/34** — note: 4 earlier failures there were **test-data coupling, not zoom** (a leftover `test` project in an inconsistent board state + hardcoded project/job counts); the suite is now self-contained (dedicated merge/deliver test projects purged+recreated each run, dynamic baseline counts, relative circle counts), so it passes regardless of pre-existing DB state. `tsc --noEmit` clean · standalone redeployed · web 200 on :3000.

**Be direct (as asked):** at very high zoom the open hub+panel *union* is larger than the canvas, so its far edges can clip — the union stays centered and **both the hub and the panel remain in view at every zoom level**, and the mock behaves identically (it is the approved spec). If you want the stronger rule “the open bubble is *fully* visible at all zoom levels”, that means capping zoom while a bubble is open (≈ canvas ÷ hub+panel size) — say the word and it’s a one-line clamp.

### 5d. Unbounded placement + auto-frame — “at 25% zoom you can’t use the whole board” (2026-11-25)

User: *“The board at 25% zoom, you cannot move the assets on the board using the entire board width and length. The usable fitting the entire board is at 75% zoom. 1. your recommendation 2. jump to it.”* — approved answers: **unbounded placement canvas** (Figma/Miro model, chosen over an enlarged fixed world) + **auto-frame the view when a circle is dropped outside the current view**.

**Root causes (verified empirically via headless CDP):**

1. **Placement was clamped to a fixed `WORLD = 1980×1150`** in three places: the drag `move` handler, and — hidden — the collision separation pass (`resolveCollisions` in `web/lib/swarm.ts`, re-run by the `placed` memo on every render, and the mock’s own `resolveCollisions`). So a drop outside WORLD snapped back to the world edge; at low zoom the visible canvas is *larger* than WORLD, so most of the board was a no-drop zone.
2. **Drag semantics mismatch between mock (spec) and live.** The mock drags **grab-and-carry** (the circle moves by exactly the pointer delta, preserving where it was grabbed — Figma-style). The live handler placed the circle’s *center under the pointer*, so the circle teleported by the grab offset on every drag. Caught by the new gate: mock landed at start+delta (Δy = +67 = the grab offset), live landed exactly on the pointer. Fixed the **live** side to match the approved mock.

**Fixes (mock = spec = implementation, kept in lockstep):**

- `web/lib/swarm.ts`: `resolveCollisions` no longer clamps into the world (unbounded settle; the content-bounds *view* clamp keeps everything visible instead); `autoArrange` signature simplified to match.
- `web/components/swarm/SwarmView.tsx`: drag `move`/`up` handlers are **grab-and-carry** (`start + pointer delta`, merge hit-test still uses the pointer position — mock parity); `commitCircleMove` keeps the unclamped commit; new `needsFrame` state + effect — when a drop lands the circle outside the canvas rect, `doFit()` frames the content (“jump to it”); in-view drags do **not** move the view (no unwanted jump).
- `docs/mockups/swarm-v2/index.html`: drag `move` unclamped, `resolveCollisions` world clamp removed, and the same auto-frame block on drop (`fitToCircles(activeCircles())` only when the circle center is outside the canvas rect).

**Verification:** new gate `unbounded.cjs` **21/21** — at 25% zoom a far-corner drop settles **exactly** at start+delta with the final center far outside the old WORLD (e.g. 5846,3267 vs 1980×1150), then the view auto-frames so the dragged circle **and all board circles are back in view**; a small in-view drag leaves zoom+pan bit-identical; **mock and live agree on all three behaviors**. `zoomregress.cjs` **11/11** (its LIVE wait was tightened to wait for rendered circles — it was racing the cold-start data fetch, a test-infrastructure race, not a product bug). `phase9_swarm_v2_ui_test.cjs` **34/34** (self-contained; cleans up its own artifacts). `tsc --noEmit` clean · standalone rebuilt + redeployed (no `next dev`) · web 200 on :3000, API 200 on :8100 · headless test profiles leave the user’s saved board state untouched (captured + restored around each run).

## 6. Open questions (mockup records your picks — the “Decisions” panel has a copy button)

| # | Question | Recommendation |
|---|---|---|
| ~~Q1~~ | ~~Mutual-swarm semantics~~ | **LOCKED (2026-11-25):** mutual = job bucket (no goal) + share links out to bubbles; move breaks links with a listed & line-highlighted warning |
| **Q2** | Can a *project* merge into a *mutual-swarm*? | **No** — project→project, mutual→mutual (locked in R3) |
| ~~Q3~~ | ~~Archive board placement~~ | **LOCKED (2026-11-25):** three-state top-right switcher — Active swarms / Delivered swarms / Archived swarms |
| ~~Q4~~ | ~~`open` button vs click~~ | **LOCKED (2026-11-25):** click opens (select+expand); no open button; action buttons (details/report/merge/mark delivered/archive) appear only while the bubble is selected |
| **Q5** | Goal: grandfather the 3 existing no-goal projects; replace-able but never clearable? (mutuals have no goal at all) | **Yes** |
| **Q6** | Merge undo: 60 s toast **and** persistent undo row on the archive card (until superseded)? | **Both** |
| **Q7** | Export formats: `.md` + `.json` + print (→ PDF via browser)? | **All three** — zero server cost |
| **Q8** | Collision: free placement + separation pass + auto-arrange button (vs packing as default)? | **Free + resolve + auto-arrange** |
| **Q9** | While expanded: may review cards be dropped onto ghost circles to re-file? | **Yes** — review and re-file in one state |
