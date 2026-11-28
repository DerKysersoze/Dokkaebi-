# MD work-log format — v1

The portable fallback for clients that can **write a file but not call tools**
(Aider, plain Ollama harnesses, ChatGPT-style artifact environments) — see
[session-capture.md](session-capture.md) §4 for the verdict: Markdown is an
*exchange format*, not the system of record. The `events` table stays truth; a
work-log file is normalized into jobs + append-only events by the importer, and
the dashboard flags the job `source: imported`.

Convention: one session = one file, typically `.dokkaebi/sessions/<id>.md` next
to the work it describes. The importer never reads paths — clients (or a local
script) send the **content**, which keeps the server stateless and safe across
machines.

```markdown
---
session_id: ws-retry-2026        # optional — stable identity for re-imports
client: aider                    # required → agent name on the dashboard
provider: openai                 # optional (default "custom")
model: gpt-4o-mini               # optional
task: Fix flaky WebSocket reconnect   # optional* (* falls back to first H1, then file stem)
repo: github.com/acme/widget     # optional
branch: main                     # optional
project: Widget                  # optional → board folder ("Unsorted" is reserved)
work_type: debug                 # optional (else inferred from the entries)
status: active                   # optional — active | paused | completed | failed
---

# Reconnect storm

Intro prose is fine — untagged headings and paragraphs are ignored.

## 2026-11-22 13:58 [user]
Why is my WebSocket dropping every minute?

## 2026-11-22 14:00 [assistant]
Suspect a missing reconnect backoff — checking the client loop.

## 2026-11-22T14:03 [progress]
Reproduced: drops after ~60s idle; a reconnect storm follows (14 sockets in 5s).

## [decision]
Exponential backoff with jitter, cap at 8s, reset on open.
```

Imported result: one job titled *Fix flaky WebSocket reconnect* under folder
**Widget**, agent `aider` (openai/gpt-4o-mini), timeline = standard intake event +
the four entries in file order, board card flagged **⤵ imported**.

## Frontmatter

A minimal `key: value` subset — no YAML dependency. All keys optional except
`client`; unknown keys are kept but ignored by the importer.

| key | meaning / default |
|---|---|
| `client` | **required.** Agent name on the dashboard (identity for agent find-or-create). |
| `provider`, `model` | Agent metadata. Defaults: `custom`, empty. |
| `task` | Job title. Falls back to the first level-1 heading in the body, then the file stem. |
| `repo`, `branch` | Shown on the card; free text. |
| `project` | Board folder (left rail). Empty → repo fallback → Unsorted. `'Unsorted'` is rejected. |
| `work_type` | One of `code · debug · research · writing · data · ops · review · support · planning`. Empty = Dokkaebi infers it from the entries. Other values are a 400 (the error names the valid set). |
| `status` | `active` (default) · `paused` · `completed` · `failed`. Applied at import unless the job was already closed by someone else — an importer never re-opens a user-closed job. (`handoff` is deliberately not supported: it carries snapshot semantics that belong to the dashboard.) |
| `session_id` | Stable identity for re-imports (see below). Required **unless** the import call reports a file name/path. |

## Body grammar

An **entry** is a Markdown heading whose text ends in a bracketed tag:

```
## <optional timestamp> [tag]     ← entry starts here
one or more lines of text          ← until the next tagged heading (or EOF)
```

- **Tags:** `progress · decision · tool_call · artifact · error · handoff · note · system`
  map 1:1 onto the event types; `[user]` and `[assistant]` are the P2 conversation
  mirrors — they land as `message` events (searchable, embedded) but never bump
  the workflow-shape fingerprint, exactly like live `job_message` turns.
- **Brackets are required on purpose:** untagged headings (`## Progress`, `# Title`)
  and free paragraphs are *prose* and ignored. This is what keeps weak-model files
  with ordinary section headers from being misread as events — the tag is the only
  thing that creates an entry, so it can't be guessed wrong. Unknown tags are a 400
  naming the offending line and the valid set (fail loud; don't silently drop work).
- **Timestamps** (`2026-11-22 13:58`, `2026-11-22T14:03Z`, offsets OK) are *advisory*:
  parsed best-effort and stored on the event as `data.worklog_ts` (client-claimed
  time; the event's own `at` is import time). An unparseable one never rejects the
  file, and ordering is always document order — seq assignment at import.
- **Multi-line** entry text is fine (blank lines preserved inside an entry); entries
  with no text are skipped and counted as `skipped_empty`.

## Idempotency & re-import

Import is keyed on a per-entry **content hash** over `(event type, role, text)` —
deliberately *not* the timestamp, so fixing a clock typo doesn't duplicate work:

- Re-import of an unchanged file = **no-op** (200, `imported_events: 0`).
- Lines added to the file = exactly those events appended, in file order.
  Existing events are never mutated — append-only truth either way.
- Two identical lines inside one file count as one entry (dedupe), not double work;
  vary the wording if both matter.
- Job identity: frontmatter `session_id`, else a short hash of the reported file
  name/path — stored in `meta.worklog_session`, so re-imports resume **the same job**
  on any machine. First import wins for identity fields (agent, task, folder…); the
  provenance stamp (`worklog_file`, `worklog_imported_at`) tracks the freshest copy.

Closed jobs: new entries after a completed/failed close are rejected with a 409 that
names how many — start a fresh session file for continued work (same rule as live
`job_log`). Unchanged re-imports of a closed file still no-op cleanly.

## Import surfaces

**REST** (`X-Dokkaebi-Token` or `Authorization: Bearer`, like every other route):

```http
POST /api/v1/worklogs
{ "content": "<full .md text>", "source_file": ".dokkaebi/sessions/ws-retry.md" }
→ 201 { session_id, job_id, created_job, entries_in_file, imported_events, skipped_existing, status }
→ 200 (same shape) when the job already existed and was resumed
```

`source_file` is display provenance only — never read server-side. There is no MCP
tool on purpose: this path exists for clients that cannot call tools (and it is not
part of the `job_*` contract published at `/api/v1/tools`).

**CLI** (reads files locally, posts their content; idempotent, hook/cron friendly):

```sh
python scripts/import_worklog.py .dokkaebi/sessions/     # dir → every *.md under it
python scripts/import_worklog.py ws-retry.md --user demo
# env: DOKKAEBI_API (default http://127.0.0.1:8100) · DOKKAEBI_TOKEN or DOKKAEBI_USERNAME/--user
```

## Notes & limits

- **Secrets:** entry text lands verbatim in events — the same redaction-at-read
  caveat as live logs (see the seed “Redaction pass” job and P1 notes). Don't paste
  keys you don't want searchable; scrub before import if unsure.
- **v1 scope:** prose about code changes, not diffs; no token/cost capture (that's
  the gateway phase); a `handoff` tag creates an event of that type but no snapshot —
  use the dashboard for real handoffs.
- Weak-model guidance: keep entries short, one thought each; tag every entry; leave
  your normal Markdown headings alone where they aren't entries.
