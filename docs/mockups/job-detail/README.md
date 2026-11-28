# Job-detail mockups — “what actually happened, in a way a human can follow”

> Status: **Proposal C is implemented** in the live app (see “Implementation
> notes” below). Mockups A and B remain proposals.
> Three mockups for redesigning the job detail page (`/job/:id`) so reviewing a
> specific job is intuitive.
> All three are rendered with the **real record for job
> `3549f436-a048-4dab-a0e4-b62f09c02a42`** (LM Studio MCP stdio fix), pulled
> from `GET /api/v1/jobs/{id}` + `/api/v1/jobs/{id}/context`, so you can judge
> the design on actual data — not lorem ipsum.

Open any of the three files directly in a browser (no build step):

| File | Proposal |
|---|---|
| [proposal-a-brief.html](proposal-a-brief.html) | **A · Mission Brief** — narrative-first |
| [proposal-b-explorer.html](proposal-b-explorer.html) | **B · Log Explorer** — search & triage-first |
| [proposal-c-inspector.html](proposal-c-inspector.html) | **C · Phase Inspector** — scan & drill-down |

Shared assets: [shared.css](shared.css) (mirrors the live dashboard's design
system), [shared.js](shared.js) (real job data + render helpers).

---

## The problem with today's page

The current page (`web/app/job/[id]/page.tsx`) shows everything as one flat
list of raw events. For job `3549f436…` that means:

- **The story is invisible.** Intake → diagnosis → failed attempt → decision →
  verification → cleanup → result all look identical: a wall of 9 paragraphs.
- **Structured facts are buried.** The agent *did* log clean machine-readable
  facts (`root_cause`, `tools_discovered`, `blocked_paths`, `tables_cleared`,
  `token_rotated`…) but they sit behind a collapsed **raw JSON** “data”
  expander. An end user has to read JSON to learn *why* the fix was chosen.
- **No outcome framing.** “What was the result?” requires reading the last
  paragraph. The one-line digest (“Final diff attached”) is weak and carries
  no substance.
- **No orientation metrics.** No duration, no error/artifact counts, no
  per-phase navigation, no copy/export affordances, nothing to jump from.
- **The diff is a stray timeline item.** Artifacts (the actual change) are
  just another event in the list, visually identical to a status blip.

## What the mockups change (shared across all three)

1. **Facts rendered, not JSON.** Every event's `data` payload becomes a
   human key→value table (`Root cause → missing 'dok' command on PATH`).
   Raw JSON remains available as a one-click expander for debugging.
2. **Phases.** The event stream is grouped into a readable story
   (Intake → Diagnosis → Blocker → Decision → Verification → Cleanup →
   Result). For this job the mapping is derived from event type + position;
   in production this is either a client-side heuristic or a small API
   addition (see below).
3. **Outcome first.** Status + a substance-bearing result line + the 4 facts
   that matter (root cause / fix / verification / cleanup) sit at the top.
4. **Orientation metrics.** Duration, event/error/artifact counts, tokens,
   cost, created/finished timestamps.
5. **Diff as a first-class artifact.** Rendered with +/- stats, file name,
   copy button — not a hidden timeline item.
6. **Honest empty states.** Code-review and handoff cards explain *why* they
   are empty for this job (change was logged as an artifact, not via
   `code_propose`) instead of silently disappearing.
7. **Copy/export affordances.** Job link, diff, phase-as-markdown, event
   JSON, full-log JSON — so a job can be quoted in a ticket, PR, or chat.

## The three proposals

### A · Mission Brief — *read it like a post-mortem*

One centered column, top to bottom: outcome → story (phases with their
events, facts, artifacts) → what changed on disk → review actions → session
meta.

- **Best for:** end users who want to *understand* what happened and why;
  the “show this to a stakeholder” view.
- **Strengths:** zero learning cost; the narrative makes the decision
  rationale (the `why` fact) impossible to miss.
- **Weaknesses:** gets long for very large jobs (200+ events); no search.
- **Effort:** low–medium. Pure presentation of existing data.

### B · Log Explorer — *triage like a log viewer*

Two panes: left rail (search, event-type filters with counts, phase list,
jump-to-error/decision/artifact) + right log (sort, density, per-event JSON
expansion, copy-all). Deliverables (artifact, code review, handoff, ask-the-log)
below.

- **Best for:** long jobs and repeat viewers who need to find one event
  quickly; debugging “why did it fail at step 47”.
- **Strengths:** scales with job length; every existing data affordance is
  power-user accessible.
- **Weaknesses:** more UI surface to build/maintain; still leaves the
  “understand the story” work to the reader (mitigated by the phase rail).
- **Effort:** medium.

### C · Phase Inspector — *scan, then drill*

Left stepper of phases (with tone-coded dots) + sticky inspector for the
selected phase (full text, facts, artifacts, copy-as-markdown), deliverables
and session meta always visible. The stepper opens with a **∗ all** option
(borrowed from B): the whole job as one event stream with phase markers —
so you can read it linearly *or* drill into any single phase.

- **Best for:** review sessions — alternating between “what's the outcome?”
  and “why did it decide that?” without scrolling; plus a one-click
  “whole story” view.
- **Strengths:** everything fits one screen; copy-phase-as-markdown is a
  killer feature for tickets/PRs; the ∗ all option covers the linear-read
  flow a pure stepper would lose.
- **Weaknesses:** more state to manage (selected phase vs. all).
- **Effort:** medium.

### Suggested decision

Ship **A as the default job page** (it fixes the core “understand what was
done” problem with the least complexity) and add **B's rail** (search +
type filters + jump links) as the long-job mode — a toggle when a job has,
say, more than 40 events. **C's “copy phase as markdown”** and the **∗ all**
view can land as small additions on A. That combination covers casual
readers, repeat triage, and quote-into-tickets without building three pages.

## What the API needs (and doesn't)

All three mockups render from data the API **already returns** — no schema
changes required:

- `jobs.*` (status, progress, tokens, cost, timestamps, headline, digest model)
- `events[]` with `type`, `text`, `data`, `at`, `seq`
- artifact `data.diff`, `code_change`, `context_md`, `handoff_chain`

Optional (nice-to-have) additions:

1. **`GET /api/v1/jobs/{id}/phases`** (or include in the job payload):
   derived phase groups — stable across renders, shareable, and lets the
   worker (which already computes digests) label phases with LLM-generated
   names when a digest model is configured.
2. **Event pagination** (`?after_seq=&limit=`) so the explorer can lazy-load
   long jobs.
3. **`data` conventions** (below) so facts render well by default.

## Richer logging — a spec for agents (so future jobs review well)

The mockups surface whatever the agent put in `data`. To make *every* job
reviewable, the agent contract (MCP `job_log` docs + `README.md` tool table)
could adopt a lightweight convention:

| Moment | `type` | Suggested `data` fields |
|---|---|---|
| Job starts / user request captured | `system` + `note` | `task`, `repo`, `error` (the exact reported symptom) |
| Root cause found | `progress` | `root_cause` (one line), evidence pointers (ports, tools, tests) |
| Attempt failed | `error` | `symptom`, `why_failed`, `blocked_paths` |
| Fix chosen | `decision` | `artifact` (file), `why` (one line) |
| Verified working | `progress` | `status`, `evidence` (e.g. `smoke_call`) |
| Side effects / cleanup | `note` | counts + what was preserved (e.g. `tables_cleared`, `token_rotated`) |
| Deliverable attached | `artifact` | `diff`, `diff_truncated` |
| Job closes | `system` | one-sentence outcome (root cause + fix + verification) |

Rules of thumb: **one fact per key, one line per value, keys snake_case** —
that's exactly what the mockups' fact renderer expects, and it makes
`context_search` / `query_ask` answers more precise too.

## Mapping back to the real app

- Design tokens, card styles, event-type colors/icons, and the status pill
  come straight from `web/components/ui.tsx` (`STATUS`, `EVENT_META`) and
  `web/app/globals.css` — so a production port should feel native.
- `web/app/job/[id]/page.tsx` already fetches `api.job(id)` + `api.context(id)`
  and subscribes to live WS updates; the mockups' components drop into the
  same data flow (the `useLive` hook keeps them live).
## Implementation notes (Proposal C — shipped)

- `web/lib/phases.ts` — `derivePhases(events, status)`: deterministic phase
  derivation (intake / work / blocker / decision / handoff / artifacts / result),
  with data-aware labels (`root_cause` → “Diagnosis”, trailing `status`/`smoke_call`
  → “Verification”, trailing note before close → “Cleanup”) and the
  “artifact → close” merge into one Result phase. Unit-tested against this
  job’s real event stream.
- `web/components/job/` — `EventCard.tsx` (type badge + facts + raw JSON),
  `Stepper.tsx` (∗ all + phases), `Inspector.tsx` (phase/all view, phase
  markers, copy-as-markdown/JSON, prev/next/∗-all nav), `DiffPanel.tsx`
  (file name, +/- stats, copy), `CopyButton.tsx`.
- `web/app/job/[id]/page.tsx` — Proposal C layout: header with status pill +
  meta, stepper + session rail, sticky inspector (defaults to the most recent
  phase), Deliverables & review (code review with approve/request-changes/
  reject, handoff context), live WS updates and auth behavior unchanged.
- Verification: `tsc --noEmit` clean, `next build` clean, phase-derivation
  unit tests + component SSR render tests (real job data) all passing.

Still to consider (from this doc): B's search/type-filter rail as a long-job
mode, and the optional `GET /jobs/{id}/phases` endpoint + logging spec above.
