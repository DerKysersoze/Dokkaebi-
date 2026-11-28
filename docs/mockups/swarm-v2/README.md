# Swarm v2 — interactive concept mockup

**Status:** for approval (see [`docs/swarm-v2.md`](../../swarm-v2.md) §5 for the decision list).
Companion to: [swarm-concepts (v1)](../swarm-concepts/README.md) · plan: [`docs/swarm-v2.md`](../../swarm-v2.md).

Open `index.html` directly in a browser (no server, no dependencies). Everything is a
**lightweight simulation** with fake data — the point is to feel the flows and record decisions.

## What you can actually do in the mock

| Try | Where |
|---|---|
| **Open a bubble by clicking it** (Q4) | click any circle — the board clears (ghosts), its jobs fan out as review cards with connector lines, and the view **auto-zooms/pans to center the hub + job cards** on screen; closing (bubble click, `Esc`, empty canvas, or `⤡ close`) **restores the exact pre-open view** (scale + position) |
| **Job card details** | each review card now shows: type + status (with “awaiting human” on handoffs), title, **one-line latest outcome**, agent + model, repo @ branch, created/updated + event count, ⇌ shared count, tokens in→out + cost · click a card for the full detail sheet |
| **Filters actually apply** | header chips `Projects / Mutuals ⇌` and `Live ● / Idle` now ghost non-matching circles on click (kind, state, and search compose together) |
| **Action buttons only when selected** (Q4) | a circle stays clean until selected — then `details · report · ✓ mark delivered · ⇥ merge · archive` (projects) / `details · report · ⇥ merge · archive` (mutuals) appear on it |
| **Re-file / share while open** (Q9) | drag a review card onto any other circle — the feed line follows it |
| **Mutual-swarm = job bucket ⇌** (Q1, locked) | the **rounded lighter-purple box** — a bucket for jobs (no goal). Drag a **bucket job onto a project bubble** → **share or move prompt** — the dialog states the consequence up front: the *move* button reads `⚠ move to “X” — breaks N shared link(s)`, an **amber warning box lists every bubble currently using the job** and says share keeps links intact; confirming *move* then raises a **second warning that lists each using bubble and lights their lines on the board** |
| **Un-share** | drag a shared job (⇌ tag) from a project bubble back onto its bucket |
| **Share lines** | faint violet lines between a bucket and each project using it — brighten when either is selected/open; red when a break-links warning is open |
| **Merge** (R1b) | two ways: ① select a circle → `⇥ merge` → drag the pulsing bubble onto another same-kind bubble, **or** ② simply drag any bubble directly on top of another same-kind bubble → confirm dialog → **UNDO** in the toast (60 s) or on the archived card; cancel = the bubble just stays where you dropped it |
| **Delivered swarms** (Q3, locked) | select a project → `✓ mark delivered` (human-only) → it moves to the **Delivered swarms** board (top-right switcher) as a **🔒 locked, read-only state**: lock badge + lock line, only `details` + `report` buttons, can't be merged/opened/accept dropped jobs (🔒 toast on blocked attempts) — but the bubble **can still be repositioned**, shared jobs from a mutual-swarm are **copied into the project at delivery** with a **dashed ⇌ border** (originals stay in their bucket), and **`↩ mark undelivered`** reopens it to Active — a **reason is required** (confirm button stays disabled until ≥5 chars) and is **recorded** with who/when (visible in the project's `details` sheet); undelivering also **reverts the delivery snapshot** — copied jobs are removed and their original ⇌ links re-established (link lines restored) |
| **Archived swarms** (Q3, locked) | select a circle → `archive` → confirm → **Archived swarms** board → `unarchive` / `undo merge` / **`delete`** (red) — hard delete from Dokkaebi: red **"THIS CANNOT BE UNDONE"** confirm, then the bubble is gone from every board; its job cards return to the unsorted tray (work kept), its archived reports are removed |
| **Three-board switcher** | header — `Active swarms (n) · Delivered swarms (n) · Archived swarms (n)` with live counts |
| **Create project / mutual** (R2/R3) | the `＋` circle (half size) pinned to a **screen corner** (default **top-left**; 📌 on the button moves it to TL/TR/BL/BR — persisted) — **slides below the yellow hint bar** while a bubble is open / merge mode, so it never covers the text — click (or drop a card) → name, **kind toggle** (project = goal required · mutual-swarm = no goal), work-type filter |
| **Zoom / pan / fit / auto-arrange** (R4a/4b) | wheel over the canvas (zoom at cursor), drag empty canvas to pan, bottom-right controls; drag circles into each other — they slide apart |
| **Filters + search-to-frame** (R4a, #6) | header chips ghost excluded circles; type in search — if any match is out of view the view **pans/zooms to frame all matches** |
| **Feed line scales with zoom** (#4) | the tray→circle drag line is drawn in screen space — it stays correct at any zoom level |
| **Drop-target highlighting** | drag a job card and hover a bubble — the target **lights up** (cyan glow) while every other job card **dims**, so the intended action is obvious; the `＋` button highlights the same way |
| **Drag refocus + candidate glow** (new) | while a bubble/mutual is **open**, grabbing any job card (review card, chip, or tray) **refocuses the board** to frame the hub + its cards + every other circle — all drop targets land in view at once; ghost circles **light up as candidates** (60% opacity + cyan ring) and the `＋` button tints; hover a valid target for the **strongest** highlight; cancel the drag (drop nowhere) and the **pre-drag view returns exactly** (scale + position) — after a drop, the view stays framed on the action |
| **Tray collapse / expand** | `→` in the left rail collapses it to a 44px strip (count stays visible); click the rail **or** the `←` button to re-open |
| **Custom ranges + export** (R1c/Q7) | select a circle → `report` → preset or custom from/to → generate → download `.md` / `.json` (real downloads) |
| **Goal required / details** (R2/Q5) | select a circle → `details` — goal (replace-able, never clearable), history, members; mutuals show "no goal by design" |
| **Record your decisions** | `✎ decisions` under the board — locked items show your feedback as-is; pick per open question, hit **copy decisions** and paste back |

## Locked by your feedback (shown as LOCKED in the Decisions panel)

- **Q1** — mutual-swarm = job bucket (no goal) + share links out to bubbles; share-or-move prompt; move breaks links with a listed, line-lit warning.
- **Q3** — three board states: Active / Delivered / Archived swarms (top-right switcher).
- **Q4** — click opens; no `open` button; action buttons only while the bubble is selected.

Still open: **Q2, Q5, Q6, Q7, Q8, Q9** (the mock implements the recommended option for each).
