# UI QoL — Defect Fix Plan (2026-11-26)

> Session `V1IRP#21mBqSOV06` · job `6260895c-46a5-4cbf-a060-2bd8823cf8bb` · **/plan — review + plan only, no production code changes this pass.**
> Two defect reports from the user after the P1–P4 build landed. Every claim below is backed by
> file:line evidence or a live headless measurement (probe script: scratchpad `probe_boards.py`, 2026-11-26 04:3x).

## D1 — Job-card drag is missing the mockup's animation

**Report:** "dragging job cards is missing the animation from the mockup."

### What the mockup does (approved reference)

Pointer-based drag with a **floating clone** — `index.html:135-137` (CSS) + `:1160-1210` (`beginJobDrag`):

| Cue | Mockup (exact) |
|---|---|
| Clone | `el.cloneNode(true)` appended to `<body>`, class `dragging`: `position:fixed; z-index:200; width:230px; pointer-events:none; opacity:.95; transform:rotate(1.5deg); box-shadow:0 18px 40px rgba(0,0,0,.65)` — **follows the pointer at +14px/+10px** |
| Source card | class `lift` → `opacity:.3` (the card sinks into the board) |
| Drop cues | `body.jobDrag` ghosts 55% · `dropHot` cyan ring · `cardsDim` other cards 35% · panel hides |
| Click vs drag | 6px threshold (`Math.hypot(...) < 6` → click = job detail) |

### What the live app does (the gap)

HTML5 native drag-and-drop — no clone, no lift, no tilt/shadow; the browser's default drag image is a static screenshot (no rotation, no shadow, OS-placed cursor offset), and the source card stays at full opacity:

- `SwarmView.tsx:1180-1185` (tray card), `:1483-1485` (circle chip), `:1620-1622` (panel card): `draggable` + `onDragStart` (dataTransfer) + `onDragEnd` + `onClick`.
- Drop targets consume HTML5 events: circle `onDragOver/onDragLeave/onDrop` (`:1419-1425`), plus button (`:1740-1742`).
- The **drop-side cues ARE present** and match the mockup: `isDropHot` ring + drop-shadow (`:1431,:1383`), ghost circles 60% (`circOpacity` `:1367`), `jobDim` chips recede (`chipOp` `:1371`), panel hide choreography (`beginJobDrag` `:821-828`), feed line (`feedLine()` `:1095-1112`).

**Root cause:** the card-lift animation is the one mockup behavior that was never ported — the live build kept HTML5 DnD for transport (which dictates the browser ghost) instead of the mockup's pointer model.

### Proposed fix (1:1 port of the mockup model)

1. **`web/app/globals.css`** — add the mockup's two classes verbatim (plus a width strategy, see 3):
   `.jobCard.lift{opacity:.3;}` · `.jobCard.dragging{position:fixed; z-index:200; pointer-events:none; opacity:.95 !important; transform:rotate(1.5deg); box-shadow:0 18px 40px rgba(0,0,0,.65);}`
2. **`SwarmView.tsx` — replace HTML5 DnD with the mockup's pointer drag** (one handler, used at all 3 card sites):
   - `onPointerDown` on the card → `beginJobDragPointer(jobId, from, el, e)`: `clone = el.cloneNode(true)`; add `dragging`; set `clone.style.width` to the source's measured width (mockup's fixed 230px was its card size; live has 3 card sizes — tray/panel/chip); append to `<body>`; `el.style.opacity = "0.3"` (the live cards carry an inline `opacity` style, so the lift is imperative, restored on end); position clone at `e.clientX+14 / e.clientY+10`; `window` pointermove/pointerup.
   - **pointermove:** clone follows pointer (+14/+10); hit-test → `setDragOver(target|null)`.
   - **pointerup:** `<6px` moved → it was a click → `openJob(jobId)` (tray/panel cards; chip = no-op, matching the mockup's `jobOver`/detail split); target circle → existing `onDropJob(jobId, target)`; `__plus__` → existing `onDropPlus(jobId)`; else cancel. Cleanup: remove clone, restore source opacity, existing `endDrag()` (clears drag state, restores the panel).
   - **Hit-test** (mockup `cardAtPoint`, live coords): pointer → canvas-relative → world via `view.pan/zoom`; nearest circle center with `d <= r+6` (over the *visible* board's `placed` circles); else the ＋ button's `getBoundingClientRect` → `"__plus__"`.
   - **Remove:** `draggable`, `onDragStart/onDragEnd`, the HTML5 `onDragOver/onDragLeave/onDrop` on circles + plus, `JOB_MIME`/dataTransfer plumbing (`:42,:1181,:1419-1425,:1740-1742`). **Keep:** `dragJob/dragFrom/dragOver` state and everything it drives (drop ring, 60% ghosts, jobDim, feed line, panel hide) — the transport changes, the cues don't.
3. **Behavior contract (action → result):** press a card → it lifts (tilted 1.5°, shadow, follows the cursor) and the original sinks to 30% · aim at a circle → cyan ring + ghosts + recede (unchanged) · release → file/re-file/＋/cancel (unchanged) · tap (<6px) → job detail (unchanged).

**Test plan (red→green, `tests/ui/test_p5.py` or extension of the drag tests):**
- RED first: pointerdown+move on a tray card → assert **no** `.dragging` clone exists and source opacity stays 1 (current behavior).
- GREEN: `.dragging` clone present (`position:fixed`, `rotate(1.5deg)` in computed transform, shadow, opacity .95), source card opacity ≈ 0.3, clone position ≈ pointer+14/10 after a move; drop on a circle → job re-filed (API check) + clone removed + opacity restored + panel restored; <6px release → job-detail navigation, no state change; cancel over empty canvas → nothing moves.

**Risk/effort:** medium (3 call sites + new handler + CSS; the drop/cue logic is reused untouched). Touch/pointer parity comes for free (the mockup's model is pointer-based; HTML5 DnD had no touch support at all). ~0.5 d.

---

## D2 — Board switch: the bubbles fill the screen

**Report:** "switch between the active/archived/delivered boards the bubbles fill the screen, this shouldn't happen."

### Live measurement (headless probe, 2026-11-26, viewport 1280×720, live data)

| Board shown | Circles | Zoom read | Note |
|---|---|---|---|
| Active (8 circles, r 48–95 world) | 8 | **36%** | circles 95–166px — normal |
| Archived (1 circle: "P2 Page Test", 9 jobs → r=236) | 1 | **36%** ← the ACTIVE board's fit | 171px circle |
| Delivered (0 circles) | 0 | **~100%** ← the ARCHIVED board's fit | — |

Each board is showing the **previous** board's fit — one board behind. Cycling active→archived→delivered→active ends with the active board at ~100%: eight circles at 264–472px each — **that is the "bubbles fill the screen" the user sees.**

### Root cause (evidence chain)

1. `switchBoard` schedules a fit that closes over the **current render's** circles — `SwarmView.tsx:469-474`: `requestAnimationFrame(doFit)` where `doFit` (`:299-309`) maps `boardCircles` from the render *before* `setBoard` committed. Classic stale closure: the fit that runs on "switch to B" is the fit of board **A** (the one being left). Two independent probe data points (archived@36%=active-fit; delivered@100%=archived-fit) confirm it.
2. Why the wrong zoom reads as "fills the screen": `fitToCircles` clamps zoom **0.25…2** (`lib/swarm.ts:255-262`) and circles have a **minimum radius 132** (`circleRadius = clamp(118+14n, 132, 236)`, `lib/swarm.ts:99`) → any sparse board fits to 100–200% zoom, rendering a 264–472px bubble. When that zoom then carries onto the next board (via the stale fit), normal boards look giant too.
3. Note the context: the "P2 Page Test" circle was archived by the user at 2026-11-26 04:22:15 (live DB `archived_at`, between my regression 04:16 and the report 04:29) — they hit D2 exactly while tidying it onto the Archived board.

### Proposed fix — board switch frames the whole world (stable scale across tabs)

**Behavior contract:** the three tabs are filters over one shared world (all circles already live in the same world space, same `pos` map). Switching tabs therefore must not re-frame the world:

- **`switchBoard` fits the UNION of all boards' circles** (all `circles` + their `placed` positions), computed fresh — not the switched-to board's circles, and not the stale closure.
- Result: identical framing on every tab; a sparse board shows its circles at the familiar active-board scale (171px here, not 472px); an empty board keeps the world framing (no jump to 100%). The `fit` button, close→FIT and boot fit keep fitting the *current* board (unchanged — those are deliberate "frame what I'm looking at" actions).

**Implementation:**
1. `doFit(list?)` — accept an explicit circle list (default: current board, as today).
2. `switchBoard`: schedule the fit via a post-commit effect so the closure is fresh — `useEffect` on `[board]` (skip mount via `prevBoardRef`) → `requestAnimationFrame(() => doFit(worldList))` where `worldList` is all circles + `placed`. (Equivalent: a latest-`boardCircles`-of-all ref read inside the rAF — the effect form is preferred; effects run post-commit with fresh data.)
3. No changes to `fitToCircles` clamps, `circleRadius`, or any other fit path.

**Test plan (red→green, new suite `tests/ui/test_p6.py`):**
- RED first (current behavior, reproducible with the live fixture state): record active zoom Z0; switch to archived → assert zoom ≈ Z0 (stale-fit symptom) — currently passes, after the fix this assertion's *meaning* flips… so instead assert the **user-visible defect**: cycle active→archived→delivered→active → final active zoom ≈ Z0 within ±5% (currently FAILS — ends ~100% vs 36%).
- GREEN: after the fix — every tab shows the same world fit (zoom equal across tabs ±1%), the single archived circle renders at active-board scale (≤ its active-board size), empty delivered board leaves the view unchanged, and boot fit / close→FIT still frame the current board (regression guards on the existing P1 T5 close→FIT assertion).

**Risk/effort:** low (one effect + one optional param; no layout-math changes). ~0.25 d.

**Probe artifact (no action):** the probe's final header click was reported as intercepted by the 1980×1150 world-layer SVG — the canvas div is `overflow-hidden` (`SwarmView.tsx:1340`), so real clicks are clipped away; Playwright hit-testing is stricter than the browser. Not user-facing.

---

## Assumptions to confirm

1. **D1:** replace HTML5 DnD with the mockup's pointer-drag model (clone + lift + 6px click threshold), reusing all existing drop cues — i.e. port the mockup 1:1. ✔/✘?
2. **D2:** board switch frames the **whole world** (identical scale on all three tabs), instead of fitting each sparse board to 100–200%. Alternative: per-board fit with the zoom capped at 100% (rejected here — with the current data the 9-job circle still renders at 472px and "fills the screen"). ✔/✘?
3. **Scope:** both fixes are UI-only (`SwarmView.tsx` + `globals.css`); no server/schema changes. Red→green per change, then full regression (P1–P4 + API). Confirm to proceed.
