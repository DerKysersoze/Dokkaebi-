# UI QoL — Review, Plan & Investigations (2026-11-25)

> **Session `V1IRP#21mBqSOV06` · /plan (review + mockup, no production code changes)**
> Methodology per user priority: *action → result must be as easy as possible to understand via design cues.*
> Every statement below is backed by file:line evidence or a query against the live DB (`dokkaebi.db`).
> Where an item was ambiguous, the chosen interpretation is flagged in **§ Assumptions to confirm**.

## 0. Scope — what "the live dashboard" is

- Default surface is the **swarm view**: `web/app/page.tsx` (view toggle, swarm default) → `web/components/swarm/SwarmView.tsx` (1713 lines).
- Layout engine: `web/lib/swarm.ts` (pure math + localStorage; **never** the source of truth).
- Data/API: `web/lib/api.ts`; server: `server/routers/projects.py` + `core/projects.py` + `core/service.py`.
- The plain "board" view (job grid) still exists alongside (`page.tsx` board branch) — item 4b's "folder view" can reuse it inline.

### Item map

| # | Item | Current state (verified) | Verdict |
|---|------|--------------------------|---------|
| 1 | Rename bubbles & mutuals | **Not supported** — PATCH has no `name` field; no UI affordance | New feature (server + UI) |
| 2 | Moveable opened swarm-card | Panel is **not** draggable (no handlers on `.panel`) | UI feature |
| 3 | Hover colour-matched border | **No** hover ring/gradient on circles | UI feature (CSS) |
| 4 | Opened card can be cut off; must fit ≥ 8 cards | Panel renders **all** jobs, no pagination; zoom floor 0.25 clips large panels | UI feature (paginate 8/page) |
| 4a | Bubbles collide with New Project button | `resolveCollisions` is circle↔circle only; plus button has **no** exclusion zone | UI feature (layout rule) |
| 4b | Next page / inline folder view for extra cards | Not present | **Suggested** (see §4b) |
| 5 | Legend collapsable + collision slide | `#legend` is static, bottom-left, no collapse | UI feature |
| 6 | New Project button: chevron, TL/TR only | Corner menu offers TL/TR/BL/BR | UI change |
| 7 | Token in/out not calculated | **Investigated** — data never written (see §7) | Doc + options |
| 8 | Bubble/swarm sharing missing | **Investigated** — UI surface dropped in Swarm v2 rebuild (see §8) | Documented for future job (no fix) |

---

## 1. Rename project bubbles & mutual-swarms after creation

**Evidence — not supported today:**
- API payload model has only `goal` + `work_type_allow`: `core/schemas.py:168` (`ProjectUpdate`); route `server/routers/projects.py:37` only calls `set_goal` / `set_work_type_allow`.
- Client mirrors that: `web/lib/api.ts:233` `patchProject(payload: { goal?, work_type_allow? })`.
- The details modal (SwarmView.tsx details section) edits goal only; no name field anywhere.

**Proposed design (action → result cue):**
- **Action:** select a circle → a new `✎ rename` action button appears next to `details / report / …` (same row, same visual weight — cue: "actions live on the selected circle").
- **Result cue:** rename dialog pre-filled with the current name; `Enter` commits; the circle's label, all `⇌ shared` wire labels, and any `+N` chip text update in place; toast: `renamed "A" → "B" (history kept)`.
- **Details modal twin:** a `name` row above `goal` with the same edit pattern as `GoalEdit` (keeps one code path, two entry points).

**Server work (required — the hard part is the cascade):**
- `ProjectUpdate` gains `name: Optional[str]`; new `service.rename_project(...)`:
  - 409 if name taken (same rule as create), 403 if renamer is not owner/member per §8 rules;
  - single transaction: `projects.name` → `jobs.project` (members) → `job_links.project_name` (shared links) → `project_summaries` (if denormalized) → `goal_history`/audit text kept as-is (history may quote old names — acceptable, it's a log);
  - append to an audit line (`renamed by/when`) so accountability matches goal history.
- Client: `pos`/`details`/`links` maps are keyed by name — re-key on rename response (or key by project id later — out of scope).

**Risk:** medium (name is a join key in 3–4 tables). **Effort:** server ~0.5 d, UI ~0.5 d, tests (phase-pattern curl + headless) ~0.5 d.

## 2. Moveable opened swarm-card (review panel)

**Evidence:** the panel div at `SwarmView.tsx:1314` (`panel absolute z-50 …`) has **no** drag handlers; its position comes solely from `cardLayout()` (`lib/swarm.ts:235`).

**Proposed design:**
- **Action:** the panel's header row (title + count + report/close) becomes a drag handle — `cursor: move`, a `⋮⋮` grip glyph on the left (cue: "grip = drag me").
- **Result:** panel follows the pointer in world space; hub→card connector lines re-route live (they're already recomputed from card centers, `SwarmView.tsx:917-925`); on release the panel stays where dropped.
- **Guards:** clamped to canvas content bounds (reuse `clampPanToContent` math); drop does **not** trigger merge/drop semantics (panel is not a circle); closing (Esc/bubble click) restores the default `cardLayout` position for next open.

**Effort:** ~0.5 d UI (pointer handlers + state `panelOffset`), low risk.

## 3. Hover border — colour-matched, diffused, fade-in

**Evidence:** circle render block (`SwarmView.tsx:1180-1290`) sets static skins (`skinBg` per state) — zero hover styling; only drag/drop/selected states exist.

**Proposed design (the cue: "glow = interactive, click opens")** — **IMPLEMENTED TECHNIQUE (2026-11-25, verified in mockup):**
- A per-circle glow element **sized to the circle itself** (`inset:0`, `border-radius` matching the skin: `50%` projects / `26%` mutuals) using an **outer `box-shadow` ring**:
  - project → light steel: `0 0 0 2.5px rgba(161,161,170,.65), 0 0 14px 5px rgba(161,161,170,.38), 0 0 30px 10px rgba(212,212,216,.20)`;
  - mutual → light violet: `0 0 0 2.5px rgba(196,181,253,.68), 0 0 14px 5px rgba(196,181,253,.40), 0 0 30px 10px rgba(237,233,254,.22)`;
  - selected/drop-hot states keep their existing cyan ring (higher priority, no change).
- **Fade:** `opacity 0 → 1` over ~180 ms ease (matches existing `transition: opacity .18s`).
- **Why box-shadow, not a gradient ring:** the first mockup revision drew a radial-gradient ring inside an `inset:-12px` element — the ring band (56–82% of the box) fell *inside* the circle at every radius (edge sits at r/(r+12) = 92–95%) and was fully covered by the opaque `.skin`. Outer box-shadows render outside the element box, so the ring hugs the edge at **all** circle sizes. Use the box-shadow approach in the live implementation (SwarmView circle render block).
- Also apply to the tray's compact chips? No — chips already change border on hover (`group-hover:border-zinc-600`); keep the cue surface-level.

**Effort:** ~0.25 d CSS/markup, negligible risk.

## 4. Opened swarm-card must always fit ≥ 8 cards (currently can be cut off)

**Evidence:**
- `cardLayout` (`lib/swarm.ts:235-256`) lays out **every** job in a 2-col grid: `panelH = rows*158 + (rows-1)*12 + 96` — with 12+ jobs the panel is ~2.3 m tall in world units.
- `fitOpen` (`lib/swarm.ts:216-230`) fits hub+panel but zoom is clamped `0.25..1.5`; below 0.25 the panel is **clipped by definition** — that's the "cut off" the user sees.
- The panel div itself has no scroll/pagination (`SwarmView.tsx:1314-1400` renders all `expandedJobs`).

**Proposed design:**
- **Page size = 8 cards (2 cols × 4 rows) — always fully visible.** `fitOpen` then fits a *known-bounded* panel, so "always fits" holds at any circle position.
- **Pager** inside the panel header: `1 / 2 · 9 jobs` with `‹ prev` / `next ›` buttons (buttons styled like the existing panel buttons — cue: same affordance family).
- Connectors draw to the **current page's** cards only (fewer, cleaner lines — bonus readability).
- Page state resets to 1 on each open (no surprises); wheel over the panel scrolls its card grid natively if the viewport is short (fallback, not the primary path).
- Keyboard: `[` / `]` or `PgUp/PgDn` while open (nice-to-have).

**Effort:** ~0.5–1 d (layout math + state + tests for "8 fit at 25% zoom on a 1280×720 canvas"), low risk.

### 4b. "If there is more… next page or folder view" — suggestion (per request)

**Recommendation: keep the 8-card pager as the primary surface, and add an inline **"folder view"** toggle in the panel header:**
- `▦ all jobs (9)` button switches the panel from the fan-out grid to a compact **board-style grid** (reuse the exact card markup of the plain board view, `web/components/job/JobCard.tsx`, at ~90% size) with its own in-panel scroll + count header.
- Why both: the fan-out page is for **review/share** (drag to re-file — the core loop); the folder view is for **scanning many** (status dots, cost, agent) without leaving the bubble. One action → two distinct result cues (fan = act, grid = scan).
- The full board view (top-right toggle) stays as the global surface — the inline folder view is *scoped to this circle*.
- If you'd rather not build both: pager only is sufficient for ≤ 24 jobs; the folder view pays off above that.

**DECISION (user, 2026-11-25): build BOTH, kept as a runtime option toggle** — "leave both as an option toggle as you built already, its useful." The live panel ships with the pager, the ▦ folder view, and the A/B switch (interaction model: the mockup's `set4b()` + `abA`/`abB` controls; switching to A hides the ▦ button and closes an open folder view).

## 4a. Nothing may sit under the New Project button

**Evidence:** `resolveCollisions` (`lib/swarm.ts:128-150`) is pure circle↔circle pairwise push; the plus button is a **screen-anchored** overlay (`SwarmView.tsx:1424-1460`) with no layout participation.

**Proposed design:**
- The plus button's footprint (74×74 px + 18 px margin) becomes a **no-go zone in screen space**.
- On every layout-relevant event (drop, auto-arrange, fit, zoom/pan end, rename) a cheap pass converts the zone to world coordinates and pushes intersecting circles out (same push math as `resolveCollisions`, one extra "obstacle" body).
- **Cue:** while a circle is being dragged, the zone shows a faint dashed outline (`border-dashed zinc-700`) so the user sees the protected area *before* the push happens (action → predictable result).
- The existing `plusTopOffset` shift (SwarmView.tsx:1053) already moves the button above the hint bar — keep that; the no-go zone follows wherever the button sits (TL or TR per §6).

**Effort:** ~0.5 d (screen↔world mapping + pass + tests), low risk.

## 5. Legend: collapsable + collision slide along the bottom

**Evidence:** `#legend` (`SwarmView.tsx:1408-1412`) is a static `absolute bottom-3 left-3` box; `#zoomctl` sits `bottom-3 right-3` (`SwarmView.tsx:1414`).

**Proposed design (literal per spec):**
- **Collapse:** a `▾/▸` chevron on the legend's left edge; collapsed state = a single icon chip (`ⓘ`) of the same height, same corner. `title`/tooltip explains each state (cue: "ⓘ = legend collapsed, click to read").
- **Collision slide:** when any circle's **screen-space** bbox overlaps the legend rect, the legend slides **right along the bottom edge** (bottom fixed, only `left` moves) until it touches `#zoomctl`'s left edge, then stops (clamped). Recomputed on pan/zoom/drop — same trigger set as §4a.
- Slide is animated (`left .25s ease`) so the movement reads as "the legend got out of the way", not a glitch.

**Effort:** ~0.5 d, low risk.

## 6. New Project button — chevron, TL/TR only

**Evidence:** corner menu currently offers `tl, tr, bl, br` (`SwarmView.tsx:1445-1452`; `PlusCorner` type `lib/swarm.ts:15`).

**Proposed design:**
- Replace the `📌` pin menu with a **chevron control** on the button's outer edge: `◄` at TL ("move me right"), `►` at TR ("move me left") — the chevron points toward the *other* allowed corner, so the icon itself previews the result.
- Only two states exist: TL ↔ TR. Persist via existing `saveSwarm({ plusCorner })` (already wired, `SwarmView.tsx:388`).
- **Migration:** a saved `bl`/`br` preference migrates to the nearest top corner (`bl → tl`, `br → tr`) on load — one-line rule in `loadSwarm` (keep the type, mark `bl/br` deprecated).
- BL/BR stay free for the legend (§5) and zoom controls — that's the point of the rule.

**Effort:** ~0.2 d, negligible risk.

## 7. Token in / token out "not calculated" — investigation

**Root cause: the counters are never written, because neither write path is exercised in this deployment. The UI is faithfully showing stored zeros.**

**Evidence chain:**
1. Storage: `jobs.tokens_in/out` default **0** — `core/models.py:94-95`.
2. Live DB: **all 22 jobs** have `tokens_in=0, tokens_out=0, cost_usd=0` (SQL aggregate on `dokkaebi.db`); **0** events of type `LLM call` exist; **0** "usage not reported" events.
3. Write path A — agent self-report: `job_status` accepts `tokens_in/out` (`core/schemas.py:218-223`) and applies them (`core/jobs.py:152-155`). No agent has ever sent them (all rows zero).
4. Write path B — gateway proxy: `core/inference.py:162-167` accumulates exact usage on every proxied LLM call ("ground truth for local inference (fixes #7)"); `core/gateway.py:177-180` returns `None` when the upstream omits `usage` (logged as "not reported", never guessed). `docs/gateway-proxy.md:9` states the proxy "is what fixes limitation #7 (self-reported/unverifiable token counts)".
5. Deployment: the gateway router is wired (`server/main.py:146`) but requires `DOKKAEBI_GATEWAY_UPSTREAM` (documented in `.env.example:36`, e.g. `http://localhost:11434/v1`) — **no `.env` exists in this workspace**, so the proxy 400s ("no upstream configured"), and no agent's LLM client is pointed at it anyway (zero `LLM call` events proves the path never ran).
6. Display: cards render `0→0 tok · $0.00` via `fmtTok` (SwarmView.tsx:62-66) — i.e. *looks* like "calculated zero", which is the confusing part.

**Options (for a future job, ordered by fidelity):**
- **A. Use the gateway proxy** (designed fix): set `DOKKAEBI_GATEWAY_UPSTREAM` (LM Studio serves `/v1` with `usage`), point the agent's LLM base-URL at the Dokkaebi gateway with `X-DokkaebI-Job` + `X-DokkaebI-Token` (per `docs/gateway-proxy.md`). Tokens + cost become ground truth automatically.
- **B. Skill instruction:** add to the dokkaebi skill a rule that agents call `job_status(tokens_in, tokens_out)` with the provider's usage before `job_complete` (works with any provider that reports usage; weaker — self-reported).
- **C. Display honesty (cheap, do with either):** when both counters are 0/null, render `tokens: not reported` (muted, with a `ⓘ` tooltip naming the two paths) instead of `0→0` — action→result cue that *missing data* ≠ *zero data*. Also add `tokens_in: null`-style display handling since DB default is 0.

**Verdict:** no UI bug; it's a data-pipeline gap. **DECISION (user, 2026-11-25): real fix = B — the skillset reports tokens** ("the skillset should report it"). Patch prepared with exact before/after text in `docs/skill-token-report-rule.md` — the skills folder is protected application data, so a human applies it (or grants access). C (display cue) stays in the build (P4). A (gateway proxy) **not scheduled**.

## 8. Bubble & mutual-swarm sharing "missing" — investigation (document only, per instruction)

**Finding: the sharing feature was built, tested, and is still fully present in API + DB — the Swarm v2 rebuild dropped only the UI surface (pips + shared ring + member add/remove).**

**Evidence chain:**
1. Spec: `docs/project-swarm.md:184-188` — "**Pips** — up to 3 initial-bubbles + a `+N` bubble, hugging the circle label's bottom-right; rendered only when `members.length > 0`. Tooltip: `shared with bionic, nic (owner)`. **Shared trait** — the double-ring / conic-edge treatment becomes **data-driven**: `members.length > 1` → on."
2. v2 spec kept it: `docs/swarm-v2.md:16` — circle = "label + `⤢ open` + chips + **pips + shared ring** + live comet"; `:35` — the v1 open window "becomes the bubble's **details** action".
3. It shipped: `docs/project-swarm.md` test log — "Phase 4 · Circle: pips + shared trait + open button + create form · ✅ 29/29 — `phase4_swarm_ui_test.cjs`".
4. Server is intact: `add_member`/`remove_member` (`core/projects.py:312-340`, owner pinned, 403/409 rules), routes `server/routers/projects.py:59-70`, client fns `web/lib/api.ts:239-246`.
5. DB proves real use: `project_members` has 5 rows, incl. `demo` (member) on "Swarm Test Project".
6. The gap: **zero** references to `addMember`/`removeMember` in `web/components/**` (grep: no matches); current `SwarmView.tsx` renders no pips and the details modal lists members read-only with no add/remove controls.
7. **Why it happened (best-supported hypothesis):** the Swarm v2 canvas was a ground-up rebuild of `SwarmView.tsx` (see completed job titles in DB: "Swarm v2: review + plan…", "Swarm v2 visual parity pass", "Swarm v2 regression debug") and the member-pip surface from the v1 canvas was not ported over — while the details modal kept a read-only `members` row (the partial remnant).

**Moved to its own plan (user instruction, 2026-11-25):** `docs/sharing-restore-plan.md` — a **different session** handles it; out of the P1–P4 queue. Full job card, scope, evidence, and test plan live there. (Original description below, kept for traceability.)

**Future job (documented, NOT to be fixed in this session):**
- **Job: "Restore sharing surface in Swarm v2 UI"** — re-add: (a) pips (≤3 initials + `+N`) hugging the circle label's bottom-right with the spec tooltip; (b) data-driven shared ring when `members.length > 1`; (c) details-modal member management (add by username via `api.addMember`, remove via `api.removeMember`, owner pip pinned with 📌); (d) headless regression test mirroring `phase4_swarm_ui_test.cjs` expectations. Reuses existing API — **no server work expected**; verify `ProjectUpdate`/list views already expose `members` (they do: `core/projects.py:139,221`).

---

## Mockup

- **Location:** `docs/mockups/ui-qol/index.html` (self-contained, open in a browser) — same convention as the approved `docs/mockups/swarm-v2/index.html`.
- It recreates the live swarm surface (tray, project bubbles, mutual bucket, share wires, legend, zoom controls, plus button) and demonstrates **all 8 items interactively**, including: hover glow (3), drag-to-move panel (2), 8-card pagination (4), plus-button no-go zone (4a), legend collapse + slide (5), TL/TR chevron (6), rename dialog (1), `tokens: not reported` cue (7), pips + shared ring + member manager (8).
- **Plus the live core loop** (verified 2026-11-25): job cards are draggable — drag from tray → file into a bubble, drag between bubbles → re-file (counts/radii update), drop on ＋ → creates a project with the job filed in (live: `create + moveJob`), click a card → job detail (live: `/job/<id>`). Drop cues match live: cyan drop-target ring, ghosts rise to 60% as candidates, other cards recede (`jobDim`).
- **View choreography (user-requested, 2026-11-25):** while a job card is dragged the open swarm-card hides (board fully visible while aiming) and returns on drop/cancel; **closing a bubble (Esc / ⤡ close / empty-canvas click) returns the view to FIT** — the same framing as the `fit` button — instead of the old 100%/origin snap.
- **4a render fix (2026-11-25, red→green `test4.cjs`):** `layoutSettle()` now calls `placeCircles()` after the collision/＋-push passes — previously the push moved the *data* (toast fired) but never the DOM, so the demo bubble sat still. Covers boot demo, drag-release settle, post-file collision settle, chevron toggle, reset.
- **4b examples (2026-11-25, red→green `test5.cjs`):** hint-bar switch `4b example: A · pager only | B · + folder view` — A hides the ▦ button (extras page to 2+), B keeps it; switching to A closes an open folder view. Both render live for the user's pick. **76/76 assertions green across 5 suites.**

## Decisions (user, 2026-11-25 — all six confirmed)

1. **Item 4:** ✔ page 1 = **exactly 8 cards (2×4)**, always fits; extra jobs go to page 2+.
2. **Item 4b:** ✅ **keep both, as the option toggle** (user: "leave both as an option toggle as you built already, its useful") — the live panel ships with pager **+** folder view **+** the A/B switch (mockup's `set4b()` interaction model, verified 16/16 `test5.cjs`).
3. **Item 5:** ✔ legend slides **right** along the bottom until it touches the zoom bar, then stops.
4. **Item 6:** ✔ chevron toggles **TL↔TR only**; saved `bl`/`br` auto-migrate to the nearest top corner.
5. **Item 7:** real fix = **B — the skillset reports tokens** (patch in `docs/skill-token-report-rule.md`; skills folder is protected → human applies). C (display cue) stays in P4. A not scheduled.
6. **Item 8:** moved to its own plan — `docs/sharing-restore-plan.md`, **different session handles it**; out of the P1–P4 queue.

> Original ask-me list below (kept for traceability).

## Assumptions to confirm (ask-me list)

1. **Item 4:** "fit at least 8 cards" = page 1 shows exactly 8 (2×4) and always fits; extra jobs go to page 2+. ✔/✘?
2. **Item 4b:** recommendation = keep pager as primary **and** add the inline "▦ folder view" (board-style grid) in the panel header. Build both, or pager-only?
3. **Item 5:** legend slides **right** along the bottom until it touches the zoom bar (literal reading). ✔/✘?
4. **Item 6:** chevron toggles only TL↔TR; saved `bl/br` preferences auto-migrate to the nearest top corner. ✔/✘?
5. **Item 7:** display option C (`tokens: not reported` cue) — approve for the plan? Gateway proxy (A) vs skill rule (B) as the real fix — which do you want scheduled?
6. **Item 8:** documented only, as instructed — confirm it should stay out of the build queue for now.

## Build order (APPROVED 2026-11-25 — all decisions closed; executes in a NEW session, see docs/ui-qol-build-handoff.md)

| Phase | Items | Why this order |
|---|---|---|
| P1 (pure UI, low risk) | 3 hover glow · 6 chevron TL/TR · 5 legend collapse+slide · 2 moveable panel | All CSS/pointer work, no data model, shippable + testable independently |
| P2 (layout rules) | 4 pagination (8/page) · 4a plus no-go zone · **4b both + A/B toggle (user-approved)** | All change layout math in `lib/swarm.ts` — keep them in one testable unit |
| P3 (server + UI) | 1 rename (cascade + audit) | Only item requiring schema/transaction care |
| P4 (display honesty) | 7-C token cue | One-line display change, any time |
| — | 7-B skill token rule | **Approved, ready to apply** — `docs/skill-token-report-rule.md` (skills folder protected; human applies) |
| — | 8 sharing restore | **Out of queue** — own plan `docs/sharing-restore-plan.md`, different session (per user 2026-11-25) |

**Test pattern (per repo convention):** curl-level API tests for P3 (rename cascade: jobs/links/summaries follow, 409 on collision, audit row written); headless browser checks for P1/P2 (hover ring present, panel draggable, 8 cards visible at 25% zoom on 1280×720, legend stops at zoomctl, plus zone pushes circles).
