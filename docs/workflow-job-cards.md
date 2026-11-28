# Workflows on the Job Card — Design Plan

> Status: **all phases implemented** — P1–P8 + Phase 4 variants (awaiting your pick) · proposed 2026-11-20 · built 2026-11-20/21
> → [Implementation log](#implementation-log)
> Scope: the **board job card** (`web/app/page.tsx`) and the small data plumbing
> behind it. The job-detail page (Proposal C, shipped) already solves "read one
> job in depth"; this plan solves "**recognize the kind of work at a glance**".

---

## 1. Why

Dokkaebi's log is already generic: typed events (`system|progress|decision|tool_call|artifact|error|handoff|note`)
plus a free JSON `data` payload per event. That is enough to carry *any* kind of
work — debugging, research, writing, data pipelines, ops incidents, reviews,
planning — not just code.

The board card, however, still reads like a code-work tracker: task + headline +
progress % + repo + diff/review badge. A "research" job and a "fix the build"
job look identical until you open them.

**Goal:** a new user glances at the board and sees, for every card in ≤ 2
seconds, (a) *what kind of work* it is, (b) *how it went* (the shape of the
workflow), and (c) *what it produced* (a substance-bearing outcome).

## 2. Workflow taxonomy

A small closed set (icon + tone + canonical facts + outcome template + progress
semantics). Unknown work falls back to **custom** — the agent's own label.
Extensible by convention, not by schema change.

| Type | Icon | Tone | Canonical `data` keys (facts) | Outcome-line template | Progress reads as |
|---|---|---|---|---|---|
| `code` | `</>` | emerald | `files`, `additions`, `deletions`, review state | "2 files · +42/−9 · approved" | % (already) |
| `debug` | `⌗` | rose | `symptom`, `root_cause`, `why_failed`, `blocked_paths`, `smoke_call` | "Root cause: missing 'dok' on PATH · fix verified" | attempts / stages |
| `research` | `⌕` | sky | `question`, `sources`, `findings`, `confidence` | "7 sources · 3 findings · confidence: high" | N sources found |
| `writing` | `¶` | amber | `words`, `draft`, `sections` | "Draft 3 · 1,240 words" | drafts / sections |
| `data` | `▦` | violet | `dataset`, `rows`, `metrics` | "12k rows · 4 metrics · 2 anomalies" | pipeline stage % |
| `ops` | `⚙` | amber | `severity`, `mitigation`, `runs_ok`, `runs_failed` | "Mitigated in 12m · 3/4 runs ok" | success rate |
| `review` | `✓` | sky | `items`, `verdict`, `findings` | "12 items · verdict: pass · 2 findings" | items reviewed |
| `support` | `✉` | zinc | `tickets`, `replies`, `resolved` | "5 tickets · 4 resolved" | resolved count |
| `planning` | `◈` | zinc | `subtasks`, `decisions`, `open_questions` | "6 decisions · 3 open questions" | subtasks done |
| `custom` | `•` | zinc | agent-chosen `label` | (agent's own line) | % or hidden |

Notes:

- The `debug` row is the one already exercised by the logging spec in
  [mockups/job-detail/README.md](mockups/job-detail/README.md) — this table
  generalizes it to all types.
- Tones reuse the existing palette (`web/lib/phases.ts` `PHASE_TONE` +
  `web/components/ui.tsx` `STATUS`), so cards stay visually native.
- Non-code jobs simply leave `repo/branch` empty; the card must never render
  code affordances (diff badge, repo chip) unless a diff/review actually exists.

## 3. How a workflow shows up on the card — the proposals

Each proposal is independent; they compose. **P1–P3 are the core.**

### P1 · Type badge — "what kind of work" *(anchor)*

A small icon+label chip in the card header, next to the agent name:

```
● scout · claude-sonnet-4        [ ⌗ debug ]        2m ago
```

- Source order: **agent-declared** (`job_create.work_type`) → **inferred** from
  events (deterministic, no LLM — same pattern as `derivePhases`) → `custom`.
- Doubles as the board filter key (P6).

### P2 · Workflow outcome line — "what it produced"

Replaces/augments the generic `◈ headline` with a **workflow-native result**
built from canonical facts:

- debug: `Root cause: missing 'dok' on PATH — fix verified by smoke call`
- code: `2 files · +42/−9 · review approved`
- research: `7 sources · 3 findings · confidence: high`
- writing: `Draft 3 complete · 1,240 words`

Falls back to today's headline when no facts exist — so nothing regresses.
Built by the digest worker (LLM) when possible, by the fact extractor
(deterministic) otherwise. This fixes the mockup's complaint that
"Final diff attached" carries no substance — for *every* workflow, not just code.

### P3 · Phase fingerprint strip — "the shape of the workflow"

A horizontal micro-stepper reusing the phase kinds + tones already defined in
`web/lib/phases.ts`:

```
[intake] ▸ [work 12] ▸ [⌗ blocker 2] ▸ [decision 1] ▸ [verify 1] ▸ [ship 1]
```

- Dots/bands sized by event count, tone-colored by kind (blocker = rose,
  decision = sky, …).
- **This is the strongest "different workflows at a glance" feature:** the
  *shape* differs per workflow — debug jobs spike at `blocker`, writing jobs are
  one long `work` run, code jobs end in `artifacts → result` with a review chip,
  ops jobs have no handoff at all. Two cards with the same status pill but
  different fingerprints tell different stories.
- Must stay cheap: **precomputed**, not derived per render (see §5).

### P4 · Fact chips

2–4 key→value chips under the outcome line, from the canonical `data` keys —
the same fact renderer `EventCard` already uses in the detail page:

```
root_cause: missing 'dok'   ·   attempts: 3   ·   verified: smoke_call
```

Capped, truncated, raw JSON still one click away on the job page.

### P5 · Workflow-native progress

The progress bar label adapts to the type, so non-code work stops faking
percentages:

| Type | Bar reads |
|---|---|
| code / data / custom | `60%` (as today) |
| research | `3/5 sources` |
| writing | `draft 2` |
| ops | `3/4 runs ok` |
| review | `8/12 items` |
| support | `4/5 resolved` |

If the agent reports no count, the bar is hidden rather than showing a
meaningless 0%.

### P6 · Board controls

- **Filter row** (alongside the status filter): chips with counts —
  `all · code 4 · debug 2 · research 1 …` (only types present).
- **Group mode** "by workflow" added to the existing agent/repo/status grouping
  toggle.
- Backend: `GET /api/v1/jobs?work_type=debug` (see §5).

### P7 · Artifact + handoff chips *(polish)*

- **Artifact icons** row: what the job produced — diff, doc, dataset, report,
  decision memo — as 12px icons derived from `artifact` events / code_change.
- **Handoff chip**: `A → B → C` (provider-colored) when a handoff chain exists —
  the resume story, already a differentiator, made visible on the board.

### P8 · Risk flags *(polish)*

Corner flags: blocker count (rose dot + n), open risks from
`summary.details.risks`, review pending (amber), job idle > threshold while
still `active` (stale). Today the card has none of these — a stuck job looks
like a healthy one.

### Recommended card (P1 + P2 + P3 + P4, with P5/P8 where applicable)

```
┌──────────────────────────────────────────────────────────────────┐
│ ● scout · claude-sonnet-4     [ ⌗ debug ]                 2m ago │
│ Fix the LM Studio MCP stdio handshake                           │
│ Root cause: missing 'dok' on PATH — fix verified by smoke call  │
│ [intake] ▸ [work 12] ▸ [blocker 2] ▸ [decision 1] ▸ [verify 1]  │
│ root_cause: missing 'dok'  ·  attempts: 3  ·  verified: smoke   │
│ ⚑ 2 blockers            $0.14 · 31k tok · via Claude Desktop    │
└──────────────────────────────────────────────────────────────────┘
```

**Suggested decision:** ship **P1 + P2 + P3 + P4 + P5** as the workflow-aware
card, **P6** as the board controls, **P7 + P8** as a polish pass. Skip
per-workflow card *layouts* (fully different templates per type) — one layout
with type-aware *content* is easier to maintain and still reads distinctly per
workflow.

## 4. What stays unchanged

- Event schema, tool surface, and the detail page (Proposal C) — this plan adds
  no required agent cooperation; agents that log today render fine (inference
  + fallbacks cover them).
- Auth, attribution, live WS flow.

## 5. Data plumbing (kept cheap by design)

Follows PLAN.md principle #3: **precompute, don't query per render.**

1. **Declaration.** `JobCreate.work_type: str = ""` (optional) → new nullable
   `jobs.work_type` column (alembic migration; `jobs.tags` already exists but a
   dedicated column keeps board filtering index-friendly).
2. **Shared taxonomy + heuristics.** New `core/workflows.py`: the §2 table as
   data, plus
   - `classify(event) → kind` (mirror of `derivePhases`'s rules, single source),
   - `infer_work_type(job, events) → type` (fact-key heuristics: `root_cause`/
     `blocked_paths` → debug; `sources`/`question` → research; diff artifact or
     `code_change` → code; …),
   - `extract_facts(events, type) → list[(key, value)]` (canonical keys first,
     capped at 4, one-line values).
   `web/lib/workflows.ts` mirrors the taxonomy (labels/icons/tones) for render;
   the heuristics live in Python and ship as precomputed values, so the client
   never re-derives work types.
3. **Phase fingerprint, precomputed.** New `jobs.fingerprint` JSON column:
   ordered `[{kind, n}]` (capped ~24 entries). Maintained in
   `_append_event` — if the new event's kind equals the last entry, increment;
   else append (amortized O(1), no event scan). Backfill = one walk of existing
   events (script or worker job). The board renders the strip from this column;
   the detail page keeps `derivePhases` (full data, same kinds) — consistent by
   construction.
4. **Digest upgrade.** `build_digest_prompt` asks for
   `{headline, work_type?, facts{}, outcome, done, in_progress, next, risks,
   open_questions}`; `generate_digest` validates the new keys. The **template
   digest** fills `work_type/facts/outcome` via `core/workflows.py` so cards are
   rich even with zero models configured.
5. **Board view.** `_job_view` gains `work_type` (declared → digest → inferred),
   `fingerprint`, `facts`, `outcome`; `list_jobs` gains `?work_type=` filter.
   Payload stays small (≤ ~1 KB extra per card) — the heavy story remains on the
   job page.
6. **Agent contract.** `job_create` tool description + README: "set `work_type`
   when you know it; log the canonical `data` keys for your workflow" — plus a
   per-type data-convention table (generalizing the existing debug table) in
   this doc / `docs/CONTEXT_MD_SPEC.md`. Optional: `GET /api/v1/jobs/{id}/phases`
   (already proposed in the mockups README) for full phase data on the detail page.
7. **Demo.** Extend `examples/demo_agents.py` (or add
   `examples/workflow_demo.py`) with a non-code story — e.g. a `research` agent
   logging `question/sources/findings` and a `debug` job with the existing
   conventions — so the board demonstrably mixes workflows.

## 6. Build phases

| Phase | Scope | Acceptance criteria |
|---|---|---|
| **1 — Card core** (client + taxonomy) | `core/workflows.py` + `web/lib/workflows.ts`; card renders P1 badge (declared/inferred), P2 outcome (facts from existing events/headline), P4 fact chips; P5 label swap | A `debug` job (existing demo) and a new `research` job show distinct badges/outcome lines on the board; zero API changes; `tsc` + pytest green |
| **2 — Precompute** (server) | migration (`work_type`, `fingerprint`); `_append_event` maintenance + backfill; `_job_view` fields; `?work_type=` filter; digest prompt/template upgrade | Board strip renders from the precomputed column (no event fetch per card); template digest (no LLM) still yields a good outcome line; `list_jobs` filter returns only that type |
| **3 — Controls + polish** | P6 filter row + group-by-workflow; P7 artifact/handoff chips; P8 risk flags; demo stories for ≥ 3 workflow types | Board with 8 mixed jobs: type, shape, outcome all legible at 2m; stale-active job shows a flag; group-by toggle works |
| **4 — Mockups for choice** (optional) | Static HTML card variants (like `docs/mockups/job-detail/`) rendered with **real** job data, 2–3 variants side by side, recommended decision | You can click through and pick the card composition before/while Phase 3 lands |

Order rationale: Phase 1 proves the *look* with no backend risk; Phase 2 makes
the strip cheap and the type stable; Phase 3 is the board chrome.

## 7. Open questions (defaults chosen — say the word to change)

1. **Taxonomy size** — 9 types + custom. Want more (e.g. `translation`, `scraping`)?
   Default: keep it small; custom covers the long tail.
2. **`work_type` on the job vs. per-phase** — one type per job (default).
   A job can still *contain* multiple workflow shapes (the fingerprint shows it);
   per-phase typing is overkill for v1.
3. **Fingerprint cap** — 24 phase entries per card; older runs merged into the
   first run of the same kind. Fine?
4. **Digest LLM prompt cost** — asking for `work_type/facts/outcome` adds tokens
   to every digest call. Default: keep (it's one call per handoff/complete, and
   the template path is free).
5. **Board density** — one card size (default) vs. compact/expanded toggle.
   Default: one size; revisit if cards feel heavy on 4–5 column boards.

## Implementation log

### P1–P8 shipped (Phases 1–3)

**Backend**
- `core/workflows.py` — the §2 taxonomy as data (`WORKFLOWS`: label/icon/tone/
  canonical facts/progress semantics), plus `classify_event`,
  `bump_fingerprint` (O(1) per event, cap 24 with tail-merge), `mark_result`,
  `fingerprint_from_events`, `infer_work_type`, `extract_facts` (newest-wins,
  list→count, canonical order, cap 4), `outcome_line`, `progress_label`,
  `work_card`. Kind vocabulary mirrors `derivePhases` exactly.
- `core/models.py` — `jobs.work_type`, `jobs.fingerprint` (JSON),
  `CodeChange.version` (unique per job).
- `core/schemas.py` — `JobCreate.work_type` (validated against the taxonomy).
- `core/service.py` — `create_job` validation; `_append_event` maintains the
  fingerprint; `complete_job`/`fail_job` apply `mark_result`; `_job_view` gains
  `work_type` (declared → digest → inferred), `fingerprint`, `facts`, `outcome`,
  `progress_label`, `handoff_count`; `list_jobs` gains `?work_type=` resolved
  **per view** (so inferred types filter, not just declared); `code_propose`
  assigns a per-job `version` and `_latest_code_change` orders by it.
- `core/llm.py` — digest prompt now asks for `work_type`/`facts`/`outcome` and
  validates them; the **template digest** fills them from `core/workflows.py`,
  so cards are rich with zero models configured.
- `core/tools.py`, `dokkaebi_mcp/server.py`, `examples/rest_client.py` —
  contract text + `work_type` pass-through.

**Migrations**
- `0004_work_types.py` — `jobs.work_type` + `jobs.fingerprint`.
- `0005_code_change_version.py` — `code_changes.version` (unique per job),
  batch-mode for SQLite.
- `scripts/backfill_workflows.py` — one-time backfill of pre-existing jobs.

**Pre-existing bug found & fixed while testing**
The “latest” code change was ordered by `created_at desc, id desc`. SQLite
`now()` has second resolution, so two proposals in the same second tied and
the UUID decided which was “latest” — approving v2 could still show v1's
`changes_requested` (smoke test flake). Fix: per-job monotonic `version`
(migration 0005), assigned in `code_propose`; `_latest_code_change` orders by
it; `version` exposed in `_change_view` and the POST /code response.
Regression test in `tests/test_workflows.py`.

**Web**
- `web/lib/workflows.ts` — client mirror of the taxonomy (labels/icons/tones;
  literal Tailwind classes).
- `web/lib/phases.ts` — `FINGERPRINT_TONE`, violet tone, `chip` classes.
- `web/components/ui.tsx` — `WorkflowBadge` (P1), `Bar` with optional label (P5).
- `web/components/job/PhaseStrip.tsx` — the fingerprint micro-stepper (P3).
- `web/app/page.tsx` — new `JobCard` (P1 badge · P2 outcome line · P3 strip ·
  P4 fact chips · P5 count progress · P7 handoff chip · P8 blocker flag +
  stale-active flag), workflow filter chips with counts (P6), and a
  group-by-workflow toggle (P6). One layout, type-aware content — no
  per-type templates (as decided).

**Tests & demo**
- `tests/test_workflows.py` — 33 tests: fingerprint bump/cap/result, inference,
  fact extraction, outcome lines, progress labels, the `?work_type=` filter,
  and the code-change versioning regression. All green; `scripts/smoke.py`
  green; `tsc --noEmit` + `npm run build` green.
- `examples/workflow_demo.py` — three stories (debug / research / writing) on
  one board, all declared via `work_type`; the same stories would be inferred
  identically from the `data` keys alone.

**Docs**
- README: tool table now documents `work_type` + a *Logging any kind of work*
  section.
- `docs/CONTEXT_MD_SPEC.md`: *Logging convention per workflow* — the §2 table
  generalized per type with when-to-log guidance (the mockups README's debug
  table remains the per-moment reference).

### Phase 4 — card variants for choice (done, awaiting pick)
- `docs/mockups/job-card/` — three static variants of the job card rendered
  with **real board data** (workspace `bionic`, 8 jobs across debug/research/
  writing/code/data/custom incl. one active), following the
  `mockups/job-detail/` pattern:
  - [variant-a-shipped.html](mockups/job-card/variant-a-shipped.html) — the current production card (P1+P2+P3+P4+P5, P7/P8);
  - [variant-b-rail.html](mockups/job-card/variant-b-rail.html) — dense: ~65% of A's height, fingerprint as a proportional band, chips dropped;
  - [variant-c-editorial.html](mockups/job-card/variant-c-editorial.html) — outcome-first: tone-tinted result panel, facts as key/value rows.
- `examples/export_card_mockup_data.py` — re-export the real data into
  `shared.js` (regenerable while the gateway runs).
- Recommendation in the mockups README: **keep A** as the default; adopt B for
  dense boards / small screens, C for outcome-heavy review views. All three are
  presentation-only swaps of the same data — no plumbing changes.
- Rendered output verified headlessly (Node DOM stub): all variants render all
  jobs with no runtime errors.
