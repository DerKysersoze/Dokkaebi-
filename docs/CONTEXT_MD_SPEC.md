# context.md — the handoff document spec

`context.md` is the portable, model-agnostic handoff artifact. When an agent's
context window is filling up (or a long job is paused), it freezes its state
into a versioned snapshot: **context.md + diff + digest**. The next agent —
any model — resumes from exactly this.

## Lifecycle

```
job.log (as you work) ──► job.handoff ──► snapshot v1 {context_md, diff, digest}
                                        ──► context.get (resume surface)
next agent continues    ──► job.handoff ──► snapshot v2 ...
```

- Each handoff bumps `version`; the chain is queryable (`handoff_chain`).
- If the agent supplies `context_md`, it is stored verbatim. If not, Dokkaebi
  drafts one from the event log (template), and the digest worker can upgrade
  the summary when a model is available.
- The agent is encouraged to author it: the template is a safety net, not a
  substitute.

## Recommended structure (the template follows this)

```markdown
# Job Context — <task>

> Drafted by Dokkaebi from N logged events (agent: name).
> The next agent should read this, verify the attached diff, then continue and update this file.

## Goal
<what the job is for, in one or two sentences>

## Completed so far
- concrete items from progress events

## Key decisions
- decisions and their rationale (decision events)

## Known issues / blockers
- failing tests, unresolved errors, dependencies

## Next steps for the next agent
1. ordered, executable steps

## Code state
- repo @ branch (base sha)
- see the attached diff for current changes

## Handoff notes
<free-form: anything the next agent must know>
```

## Resume contract (for the successor agent)

1. `context.get(job_id)` → read `context_md`, `diff`, `last_events`, review state.
2. Write `context_md` to `CONTEXT.md` in the repo (or `.dokkaebi/CONTEXT.md`).
3. Verify the diff applies against the base ref; reconcile with the working tree.
4. Continue the work; `job.log` as you go; propose code changes for review.
5. When done (or when your context fills again): `job.complete` / `job.handoff`.

## Rules of the road

- **Log as you go, handoff before you die.** The event log is the source of
  truth; context.md is a snapshot of your understanding at a point in time.
- Diffs are stored inline up to `DOKKAEBI_DIFF_INLINE_MAX` bytes (default 256 KB);
  larger diffs are truncated with a visible marker — keep proposals focused.
- context.md is plain Markdown on purpose: human-readable, diffable, portable
  into any repo, and consumable by any model.

## Logging convention per workflow

Dokkaebi is a log for **every** kind of work — not just code. Set
`work_type` on `job_create` when you know it (or leave it empty; Dokkaebi
infers it from your `data` keys), and log the **canonical `data` keys** for
your workflow as you go. Optionally set `project` on `job_create` to declare
the board's left-rail container — otherwise the job files under its repo,
then Unsorted, where a human can sort it later ([Project Folders](project-folders.md)). The board card renders up to 4 of them as fact
chips and builds the outcome line from them — deterministically, no LLM
required (`core/workflows.py`).

| `work_type` | Canonical `data` keys | When to log them | Reads as |
|---|---|---|---|
| `code` | `files`, `additions`, `deletions` | file counts as you work; final count + review state at close | “2 files · +42/−9 · approved” |
| `debug` | `symptom`, `why_failed`, `blocked_paths`, `root_cause`, `smoke_call`, `attempts` | `symptom` at intake; `why_failed`/`blocked_paths` on each failed attempt; `root_cause` when found; `smoke_call` when verified | “Root cause: X · fix verified” |
| `research` | `question`, `sources`, `findings`, `confidence` | `question` at intake; `sources` as you consult; `findings` + `confidence` at close | “7 sources · 3 findings · confidence: high” |
| `writing` | `words`, `draft`, `sections` | `draft` number + `words` at each revision | “Draft 2 · 1,240 words · 9 sections” |
| `data` | `dataset`, `rows`, `metrics` | dataset name + row counts per pipeline stage; `metrics` with anomalies at close | “12k rows · 4 metrics · 2 anomalies” |
| `ops` | `severity`, `mitigation`, `runs_ok`, `runs_failed` | `severity` at intake; `mitigation` when applied; run counts at close | “Mitigated · 3/4 runs ok” |
| `review` | `items`, `verdict`, `findings` | `items` as you work through the checklist; `verdict` + `findings` at close | “12 items · verdict: pass · 2 findings” |
| `support` | `tickets`, `replies`, `resolved` | counts as they change | “5 tickets · 4 resolved” |
| `planning` | `subtasks`, `decisions`, `open_questions` | counts as the plan firms up | “6 decisions · 3 open questions” |
| `custom` | `label` (+ any of the agent’s own keys) | the agent’s own conventions — the card shows up to 4 of them | the agent’s own line |

**Rules of thumb** (the fact renderer expects exactly this):

- one fact per key, one line per value, keys `snake_case`;
- lists become counts automatically (`blocked_paths: [a, b]` → `2`);
- the newest value for a key wins, so re-log `status`/`verdict` when they change;
- values longer than ~120 chars are truncated on the card — keep the key line
  short and put the detail in the event `text`.

The `debug` row is the one already exercised in the job-detail spec
([mockups/job-detail/README.md](mockups/job-detail/README.md) — “Richer
logging” table, which stays the per-moment reference for debugging jobs);
this table generalizes it to every workflow.

Full design: [workflow-job-cards.md](workflow-job-cards.md) ·
working example: `examples/workflow_demo.py` (debug + research + writing,
all declared via `work_type` — the same stories are inferred identically
from the `data` keys alone).
