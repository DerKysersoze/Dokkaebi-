# Item 7 fix (B) — Skill rule: "the skillset should report" tokens

> **Status:** APPROVED by user 2026-11-25 ("5. the skillset should report it") — **ready to apply, blocked on access**.
> The target file lives in a **protected application-data folder**: an automated write attempt was
> denied on 2026-11-25 (`C:\Users\Nicho\.lmstudio\skills\dokkaebi` = protected). A human must apply
> this (or grant access to the folder). Nothing else in this plan depends on it.

## Context (one paragraph)

Item 7 ("token in & out not calculated") is **not a UI bug** — the counters are never written because
neither write path runs in this deployment (all 22 jobs have `tokens_in/out = 0`, zero `LLM call`
events, no `.env` → no gateway upstream). See `docs/ui-qol-plan.md` §7 for the full evidence chain.
Options were: **A** gateway proxy (ground truth), **B** skill rule (agent self-report), **C** display
honesty (`tokens: not reported`). The user chose **B** as the real fix and kept **C** as the display
cue (P4). A is not scheduled.

## Target

`C:\Users\Nicho\.lmstudio\skills\dokkaebi\SKILL.md` — two small edits (Step 3 + Step 5).

## Exact edit 1 — Step 3, "Progress/state" bullet

**Find (current text):**

```
- **Progress/state** — `job_status(job_id, status="active", progress=<0-100>)` at natural milestones. Include `tokens_in`/`tokens_out`/`cost_usd` when you have real numbers.
```

**Replace with:**

```
- **Progress/state** — `job_status(job_id, status="active", progress=<0-100>)` at natural milestones. **Tokens — report, never guess:** include cumulative `tokens_in`/`tokens_out` (and `cost_usd` when known) whenever the provider or harness exposes usage (e.g. LM Studio session usage); otherwise omit the fields — the dashboard renders `tokens: not reported`, which is the honest state (missing ≠ zero).
```

## Exact edit 2 — Step 5, "Finish" section

**Find (current text):**

```
## Step 5 — Finish

- **Success:** `job_complete(job_id, summary_note="<result> — session <uniqueID>", diff="<final diff>")`.
```

**Replace with:**

```
## Step 5 — Finish

- **Final token report (required):** before completing, make one last `job_status` call with the final cumulative `tokens_in`/`tokens_out` (and `cost_usd` when known) so the job card carries real usage. If the provider/harness never exposed usage, skip it rather than fabricate numbers — the dashboard shows `tokens: not reported`.
- **Success:** `job_complete(job_id, summary_note="<result> — session <uniqueID>", diff="<final diff>")`.
```

## Why this wording

- **Report, never guess** — the failure mode that produced "fake 0→0" is an agent inventing numbers;
  the rule explicitly forbids it.
- **Omit, don't zero** — combined with display cue C, an omitted counter renders as `tokens: not
  reported ⓘ` (the mockup implements this: `tokLine()` in `docs/mockups/ui-qol/index.html`), so
  *missing data* and *zero data* are visually distinct.
- **Cumulative** — matches `job_status` semantics (running totals, per the MCP schema).

## Verification (after applying)

1. Next agent session: watch the Dokkaebi job timeline — `job_status` events should carry `tokens_in/out` whenever the harness exposes usage.
2. Dashboard job card: real numbers where reported; `tokens: not reported` (P4 cue) where not — never a bare `0→0`.
3. If numbers still never appear: that means the harness isn't exposing usage to the agent — the remaining lever is then option A (gateway proxy), which stays unscheduled unless requested.
