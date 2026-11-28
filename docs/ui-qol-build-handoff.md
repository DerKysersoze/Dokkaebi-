# Handoff — UI QoL Build (P1 → P4) · for the NEW session

> Created 2026-11-25 by the mockup session (job `90d45bc4-97bd-4bd3-b945-9e68e65ea6b8`, completing).
> The user has approved the full build and asked it to run in a **new session**. Read this, then the docs below, before writing any code.

## Dokkaebi reporting (required — dokkaebi skill)

- **Session unique ID — REUSE (do not generate): `V1IRP#21mBqSOV06`** (validate: `python C:\Users\Nicho\.lmstudio\skills\dokkaebi\gen_id.py "V1IRP#21mBqSOV06"` → VALID).
- MCP server name: `DOKKAEBI - MCP - TESTING` · agent: `bionic-agent` (agent_id `96589e8c-e385-4b70-9437-484753e2e719` — re-registering the same name returns the same id).
- **Create a NEW job** for the build (work_type `code`), `tags` include `dokkaebi-session:V1IRP#21mBqSOV06`, `meta` = `{"unique_id":"V1IRP#21mBqSOV06","references_job":"90d45bc4-97bd-4bd3-b945-9e68e65ea6b8"}`.
- Log continuously (`job_log` types: progress | decision | tool_call | artifact | error | note — closed set); `job_status` at milestones; finish with `job_complete` (summary_note includes the unique ID).

## Mission

Implement the approved UI QoL build on the **live dashboard**, phases in order **P1 → P2 → P3 → P4**. The mockup is the **approved design reference** — port its interaction models 1:1 (it is proven: 76/76 jsdom assertions).

## Read first (in order)

1. `docs/ui-qol-plan.md` — plan + file:line evidence + **Decisions** (all six closed 2026-11-25) + build order + test pattern.
2. `docs/mockups/ui-qol/index.html` — working reference implementation (open in browser; every behavior demonstrated live).
3. `web/components/swarm/SwarmView.tsx` — primary build target (1713 lines; circle render block, panel, legend, zoom, plus button, details modal).
4. `web/lib/swarm.ts` — layout engine (pure math; P2 lives here).
5. `docs/skill-token-report-rule.md` — item 7 fix **B**: exact `SKILL.md` before/after patch. **Human applies it** (skills folder = protected app data; an automated write was denied 2026-11-25). Not part of the code build.
6. `docs/sharing-restore-plan.md` — item 8: **OUT OF SCOPE** for this build (its own session, per user).

## Approved scope (user decisions, 2026-11-25)

| Phase | Items | Notes |
|---|---|---|
| **P1** (pure UI, low risk) | 3 hover glow · 6 chevron TL↔TR (saved bl/br auto-migrate) · 5 legend collapse + slide **right** along bottom, stop at zoom bar · 2 moveable panel (⠿ header drag) | CSS/pointer work, no data model |
| **P2** (layout, `lib/swarm.ts`) | 4 pagination — page 1 = **exactly 8 (2×4)**, extras page 2+ · 4a ＋ no-go zone (screen-anchored exclusion + push pass) · **4b BOTH** pager + ▦ folder view **+ A/B option toggle** (user: "leave both as an option toggle as you built already, its useful") | one testable unit |
| **P3** (server + UI) | 1 rename (name in `ProjectUpdate`, `service.rename_project`, cascade jobs/links/summaries, 409/403, audit row) | only schema/transaction care item |
| **P4** (display honesty) | 7-C `tokens: not reported` cue (mockup `tokLine()` pattern) | one-liner |
| **Out of queue** | 7-A gateway (not scheduled) · 7-B skill patch (human applies) · 8 sharing (own session) | — |

## Proven techniques to port (do NOT rediscover — all red→green verified in mockup)

- **Hover glow (3):** outer `box-shadow` ring — steel `rgba(161,161,170,…)` projects / violet `rgba(196,181,253,…)` mutuals; `opacity 0→1` ~180 ms. A gradient ring *inside* an inset element is INVISIBLE (edge sits at 92–95% of the glow box — covered by opaque skin). See plan §3.
- **4a push must render:** any pass that moves position data must also apply it to the DOM (mockup bug: toast fired, bubble sat still — fixed with `placeCircles()` in `layoutSettle()`). Data change ≠ visual change.
- **Close → FIT:** closing a bubble/mutual returns the view to fit (mockup `closeHub()` → `fitToCircles`), not a 100%/origin snap.
- **A/B toggle (4b):** `set4b("A"|"B")` — A hides the ▦ button and closes an open folder view; B restores. Default B.
- **Swarm-card hides while a job card is dragged**, returns on drop/cancel (mockup `S.panelHidden` + `drawWires` guard).
- **Click-vs-drag threshold 6 px** (matches existing circle drag).
- **Mutual circles are squashed** (`height = 0.82n`) — true center math: `top = p.y − r` for both kinds (test-mirror gotcha, already hit once).

## Rules of engagement (user's standing rules — bracketed = high priority)

- `[Behavior: If in doubt, stop and ask questions]`
- `[Review and confirm, do not assume, back up statement with proof if possible]`
- Design methodology (user's words): *"action → result must be as easy as possible to understand via design cues."*
- **Red → green per change:** failing test first (assert DOM/behavior, mirror the math), then fix, then full regression. jsdom harness pattern: scratchpad `mockup-smoke/test{,2,3,4,5}.cjs` from this session (scratchpads are per-session — recreate in the new session's scratchpad; pattern: `JSDOM(html,{runScripts:"dangerously"})`, capture `jsdomError` + `window "error"`, structural/math-mirrored assertions — jsdom has no layout, canvas 0×0 → zoom clamps 0.25).
- **No git history in this repo** — evidence must come from code:line + `docs/` + live `dokkaebi.db`.
- User gives terse defect reports; expect the same loop in the build session: report → review vs live code → fix → prove → reopen browser.

## Definition of done (this build)

- P1–P4 merged into live `SwarmView.tsx` / `lib/swarm.ts` / (P3) server, each phase red→green with headless/curl tests per the plan's test pattern.
- Mockup behaviors indistinguishable from live in the 8 items' core interactions.
- Job completed in Dokkaebi with the unique ID in the summary note.

---

## Build log — COMPLETE 2026-11-26 (session `V1IRP#21mBqSOV06`, job `f2dcaf4d-5838-499d-b075-b631bfa25d36`)

| Phase | Red→green | Suite (final) |
|---|---|---|
| **P1** | prior session | `tests/ui/test_p1.py` **46/46** (hover glow · chevron TL↔TR · legend collapse+slide · moveable panel · choreography) |
| **P2** | prior session | `tests/ui/test_p2.py` **40/40** (8-card pages · pager · ▦ folder · A/B toggle · ＋ no-go zone — settle math mirrored verbatim, Δ=0.01px) |
| **P3 server** | prior session | `tests/test_projects_rename.py` **9/9** + full API 143/143 + live smoke |
| **P3 UI** | this session | `tests/ui/test_p3.py` **31/31** — ✎ rename action row (15/15) · details-modal twin `.nameEditRow` (8/8) · 409 guard cues, dialog stays open on rejection (7/7) |
| **P4** | this session | `tests/ui/test_p4.py` **11/11** — `tokens: not reported ⓘ` (amber #d6a35c, title names both write paths) for never-written counters; green `1.2k → 3.4k tok · $0.42` (mockup `tokLine` format) once `PATCH /status` writes them |

**Final full regression (this session, final build):** P1 46/46 · P2 40/40 · P3 31/31 · P4 11/11 · `pytest tests/` 143/143 — zero failures.

**Notes for future sessions:**
- P3 UI lives in `web/components/swarm/SwarmView.tsx`: `doRename()` (one code path — dialog `RenameDialog` + details-modal `NameEdit` twin), `data-act` on every action-row button, `renameDlg`/`data-go`/`detModal`/`nameEditRow` selectors (the test contract).
- `tests/ui/test_p2.py` `make_fixtures` now also **unarchives** the "P2 Page Test" fixture if a prior cleanup archived it (happened 2026-11-26 03:18, between P2-green and P3-server work) — the test is fully re-runnable.
- Token display rule (P4): DB default 0 = **no data** → explicit cue; `tokens_in>0 || tokens_out>0` → real line. Write paths: agent `job_status` self-report (`PATCH /api/v1/jobs/{id}/status`) or the gateway proxy (not scheduled — plan §7-A).
- Out of queue (unchanged): 7-A gateway, 7-B skill patch (human applies — `docs/skill-token-report-rule.md`), 8 sharing restore (`docs/sharing-restore-plan.md`).
