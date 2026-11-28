# Plan — Restore sharing surface in Swarm v2 UI (item 8)

> **Status:** PLANNED — carved out of the UI QoL build on user instruction (2026-11-25): *"move this to its own plan for a different session to handle."*
> **A different session handles this.** New Dokkaebi session ID + new job (do not continue an existing UI-QoL job); reference this file.
> **Work type:** UI only. **No server work expected** — the sharing API + DB are intact and were live in v1.

## 1. What was built (and dropped)

Bubble & mutual-swarm **sharing** shipped in Swarm v1 — pips, shared ring, member add/remove — was
tested (Phase 4 · ✅ 29/29, `phase4_swarm_ui_test.cjs`), and is still fully present in **API + DB**.
The **Swarm v2 rebuild** (ground-up rewrite of `SwarmView.tsx`) dropped only the UI surface. The
details modal kept a read-only `members` row — the partial remnant.

### Evidence chain (verified 2026-11-25)

1. **Spec (v1):** `docs/project-swarm.md:184-188` — "**Pips** — up to 3 initial-bubbles + a `+N` bubble, hugging the circle label's bottom-right; rendered only when `members.length > 0`. Tooltip: `shared with bionic, nic (owner)`. **Shared trait** — the double-ring / conic-edge treatment becomes **data-driven**: `members.length > 1` → on."
2. **Spec (v2) kept it:** `docs/swarm-v2.md:16` — circle = "label + `⤢ open` + chips + **pips + shared ring** + live comet"; `:35` — the v1 open window "becomes the bubble's **details** action".
3. **It shipped:** `docs/project-swarm.md` test log — "Phase 4 · Circle: pips + shared trait + open button + create form · ✅ 29/29".
4. **Server intact:** `add_member`/`remove_member` at `core/projects.py:312-340` (owner pinned, 403/409 rules); routes `server/routers/projects.py:59-70`; client fns `web/lib/api.ts:239-246` (`addMember`/`removeMember`).
5. **DB proves real use:** `dokkaebi.db` → `project_members` has **5 rows**, incl. `demo` (member) on "Swarm Test Project".
6. **The gap:** zero references to `addMember`/`removeMember` in `web/components/**`; current `SwarmView.tsx` renders no pips; details modal lists members read-only, no add/remove controls.
7. **Why (best-supported hypothesis):** v2 was a ground-up canvas rebuild (DB job titles: "Swarm v2: review + plan…", "Swarm v2 visual parity pass", "Swarm v2 regression debug"); the v1 pip surface was not ported.

## 2. Scope (build exactly this)

1. **Pips** — ≤ 3 initial chips + `+N`, hugging the circle label's bottom-right; rendered only when `members.length > 0`; tooltip `shared with bionic, nic (owner)` (per spec above).
2. **Shared ring** — data-driven: `members.length > 1` → double-ring / conic-edge treatment on the circle skin.
3. **Details-modal member management** — add by username (`api.addMember`), remove (`api.removeMember`); **owner pip pinned** (removal → 403 toast, mirroring server rule); unknown user → 404; duplicate → 409 (mirror server semantics in the cues).
4. **Headless regression test** mirroring `phase4_swarm_ui_test.cjs` expectations (see §4).

### Out of scope

- Any server/schema change (API exists; verify with curl first, don't assume — if a call 404s, stop and re-investigate before writing UI).
- Sharing with users outside this workspace (server already 404s those — surface it as a cue, don't bypass).
- Cross-swarm link management (the `job_links`/share wires are a separate surface and stay as-is).

## 3. Build references (design is already proven)

| Reference | Use |
|---|---|
| `docs/mockups/ui-qol/index.html` | **Working visual reference** — pips (`pipHTML`), `sharedRing`, details member manager (add/remove, owner pin, 403/404/409 cues) all interactive. Copy the interaction model 1:1. |
| `web/components/swarm/SwarmView.tsx` | Circle render block + details modal — insertion points for pips/ring/member controls. |
| `web/lib/api.ts:239-246` | `addMember`/`removeMember` client fns (currently unused by UI). |
| `core/projects.py:312-340` | Server semantics to mirror in cues (owner pinned, 403/409). |
| `dokkaebi.db` → `project_members` | Seed for visual checks (5 real rows). |

## 4. Test plan (repo convention)

1. **API (curl, phase-pattern):** add member → 200/201; duplicate → 409; remove → 200; remove owner → 403; unknown user → 404; `GET /projects` exposes `members` (it does: `core/projects.py:139,221`).
2. **UI (headless, jsdom/playwright-style):** pips render iff `members.length > 0`; `+N` overflow at 4+ members; shared ring appears iff `members.length > 1`; details add → pips + ring update live; remove → update; owner row shows pinned cue and removal is refused; toasts match server semantics (403/404/409).
3. **Red→green discipline** for every step (repo pattern established in `docs/mockups/ui-qol` + `ui-qol-plan.md` mockup section).

## 5. Acceptance

- A circle with ≥ 2 members shows pips + shared ring, matching v1 spec (`docs/project-swarm.md:184-188`) and the mockup's proven styling.
- Adding/removing members from the details modal updates pips + ring live; owner stays pinned.
- Regression test green; no server changes required.

## 6. Sizing

UI ~0.5–1 d (pips + ring are CSS/markup on the existing circle render block; member manager reuses the mockup's interaction code). Tests ~0.5 d. **Total ≈ 1–1.5 d.**
