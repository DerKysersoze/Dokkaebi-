# Native transcript import — v1

The P5 answer for clients that **can't cooperate but leave a native export behind**
(all three registered formats implemented) — see
[session-capture.md](session-capture.md) §5. Same contract as the MD work log: one
file = one job, `events` table stays truth, board card flagged `source: imported`.
The only difference is what gets parsed — vendor-native records instead of tagged
Markdown — and it flows through the **same ingestion core**
(`core.service._ingest_entries`) as [md-worklog-format.md](md-worklog-format.md),
so idempotency, identity, and lifecycle semantics are identical.

## Formats (registry)

| format | source files | status |
|---|---|---|
| `claude-code-jsonl` | Claude Code sessions: `~/.claude/projects/<project-slug>/<session>.jsonl` — one line = one JSON record | ✅ implemented |
| `lm-studio-chat` | LM Studio conversation JSON: `<epoch-ms>.conversation.json` (the app's Conversations folder, e.g. `%USERPROFILE%\.lmstudio\conversations`, or Bionic's per-project `conversations/`) | ✅ implemented |
| `chatgpt-export` | ChatGPT data-export conversations: `conversations.json` / sharded `conversations-NNN.json` inside the export ZIP (one call = one conversation object; the CLI fans out whole zips) | ✅ implemented |

Unknown format → 422 at the boundary naming the valid set. Empty content or a file
with no importable messages → 400 with an actionable message (no silent empty jobs).

## Claude Code JSONL — record→event mapping

Built and verified against real 2.x session files (both main-line sessions of one
project, plus unit fixtures covering the edge cases below). Malformed lines are
skipped without failing the file — crash-torn final lines do happen. Records that
lost their top-level `type` but kept `message.role` are recovered from the role
instead of being silently dropped (verified by fixture; real files always carry it).

| source | becomes |
|---|---|
| user text blocks | `message` mirror, `data.role: user` — renders in the P2 chat lane. Whole-block `<ide_opened_file>…</ide_opened_file>` IDE state injections are dropped (context noise, not the prompt) |
| assistant `text` blocks | `message` mirror, `data.role: assistant` |
| assistant `thinking` blocks | **skipped** — internal reasoning, not work log |
| assistant `tool_use` blocks | `tool_call` event; text = `Name: <args digest>` (compact JSON, truncated at 300 chars so the timeline stays readable); full args in `data.args` (≤2048) + tool name in `data.tool`, so calls stay searchable and the payload is preserved |
| user-side `tool_result` blocks | `note`, text `[result] <Tool> result: …`; **`error`** when flagged `is_error` (`[error] <Tool> result: …`) — a failed tool call is a blocker, so the card says so. Digest ≤800 chars; tool name resolved via `tool_use_id` |
| `ai-title` records | job task (last title wins — Claude Code refines it); when no title exists, the first real user prompt |
| record `sessionId` | stable job identity for re-imports (`meta.worklog_session`) |
| record `cwd` / `gitBranch` | repo = **basename** of cwd → board folder; branch shown on the card (works for Windows and POSIX paths) |
| assistant `message.model` | agent model. Agent name is fixed to `claude-code`, provider `anthropic` — identity must not depend on which record happens to carry a field first |
| `queue-operation`, `file-history-snapshot` records | skipped — noise, not work |

Imported result: one job titled from the session's own title under the repo folder,
timeline = standard intake event + the records in file order, card flagged **⤵ imported**.
Conversation mirrors flow into full-text/semantic search and handoff context for free
and never bump the workflow fingerprint — the P2 rule applies because they use the
same `message` events.

## LM Studio conversation JSON — record→event mapping

One file = one conversation object (not line-delimited). Built against the 0.3.x
structure as documented by LM Studio's FAQ and verified by community converters
handling real exports — no local sample existed on this machine, so the parser is
defensive by design: **every field degrades instead of failing** (LM Studio itself
warns the structure is not a stable contract).

| source | becomes |
|---|---|
| user / assistant visible text of the selected version | `message` mirror with `data.role`, one entry per message — multiStep replies concatenate their `contentBlock` steps in order |
| `currentlySelected` index | picks which version imports (rejected regenerations stay out); invalid/missing → first version, matching known-good converters |
| literal `thinking…` spans inside text; version-level `reasoning_content` | **skipped** — internal reasoning, same policy as Claude Code's thinking blocks |
| non-text content blocks, `debugInfoBlock` steps, other roles (`tool`, …) | skipped in v1 (no tool/plugin step capture yet) |
| `lastUsedModel.indexedModelIdentifier` / `.identifier` (else the first step's `genInfo`) | agent model — identifier kept as-is; agent name fixed to `lm-studio`, provider `custom` |
| conversation `name` (else the first user message) | job task |

No repo/branch context in conversations → cards fall back to Unsorted. Identity:
conversations carry no id inside the document, so the stable re-import key is the
reported file name (`<epoch-ms>.conversation.json`) — exactly like the MD path.
**Idempotency twist:** this format has no per-record uuid, so salts are positional
(`msg-<i>`). Unchanged chats and appended turns (the common case) re-import
cleanly; a mid-file edit would re-log later turns as new events — append-only
truth tolerates duplicates, never mutation.

## ChatGPT export — record→event mapping

One file = one conversation object (an element of `conversations.json` or a
shard). Built against the 2026 export shape documented by community parsers that
process real exports: sharded files, part-zip wrappers, and dropped `children`
fields. The REST endpoint takes **one conversation per call**; the CLI fans out a
whole export (including nested part-zips) to one job per conversation.

| source | becomes |
|---|---|
| user/assistant visible text on the current branch | `message` mirrors — the branch is walked **up the parent links from `current_node`** and reversed, so edits/regenerations stay as sibling branches out of the import (newer exports dropped `children`; every maintained parser reads it this way) |
| node ids (`u-…`, `a-…`) | the entry salts — stable natural identity; a later re-export of the same chat appends exactly its new turns, old ones no-op |
| nodes flagged `metadata.is_visually_hidden_from_conversation` | dropped (injected model-internal notes) |
| `system` / `tool` role nodes; image and code-execution parts | skipped in v1 — visible conversation text only, no attachments/outputs |
| message `create_time` (epoch s) | advisory `data.worklog_ts` — the one format that carries per-message client times into events |
| `conversation_id` / `id` | stable job identity for re-imports — in-document, so it survives renames and re-exports on any machine |
| `title` (else first user prompt) | job task |
| `default_model_slug` | agent model — agent name fixed to `chatgpt`, provider `openai` |

Crafted/broken exports are guarded against: parent cycles terminate via a visited
set, bare link-only nodes and non-dict entries are skipped, and arrays or foreign
JSON get an actionable 400 naming the right next step (CLI for whole exports).

## Idempotency & re-import — same core, salted entries

Same rules as [md-worklog-format.md](md-worklog-format.md) "Idempotency & re-import",
with one deliberate difference:

- Per-entry hash = sha256 over `(event type, role, text)` **plus a per-occurrence
  `salt`** (Claude Code: record uuid + block ordinal; LM Studio: message position;
  ChatGPT: node id). MD logs use an empty salt — byte-identical to the P3 hash,
  so previously imported jobs still re-import as no-ops.
- Why the salt: transcripts legitimately repeat themselves — the same tool called
  twice with identical args is two real actions, and both must import. Hand-written
  MD logs treat repeated lines as one entry (accidental copy, not double work).
- Salts live in the file itself, so re-import of an unchanged file = **no-op**
  (200, `imported_events: 0`), and records Claude Code appends later import exactly
  their entries. Verified against real sessions: first pass imported every timeline
  entry, immediate re-run resumed the same job with 0 imported / all skipped.

Job identity (`sessionId`, else a short hash of the reported file name), closed-job
409s (an importer never re-opens work someone closed), and provenance stamping
(`worklog_file`, `worklog_imported_at`) are identical to the MD path.

## Import surfaces

**REST** (`X-Dokkaebi-Token` or `Authorization: Bearer`, like every other route):

```http
POST /api/v1/transcripts
{ "format": "claude-code-jsonl", "content": "<raw .jsonl text>", "source_file": "~/.claude/projects/x/sid.jsonl" }
→ 201 { session_id, job_id, created_job, entries_in_file, imported_events, skipped_existing, skipped_empty, status }
→ 200 (same shape) when the job already existed and was resumed
```

`content` is the raw file text — the server never reads client paths (`source_file`
is provenance display only). No MCP tool on purpose: this path exists for clients
that leave files rather than call tools, so it sits outside the `/api/v1/tools`
contract (same reasoning as P3).

**CLI** (reads files locally, posts their content; idempotent, hook/cron friendly):

```sh
python scripts/import_transcript.py ~/.claude/projects/<project-slug>/   # dir → every *.jsonl under it
python scripts/import_transcript.py <session>.jsonl --user demo
# LM Studio conversations (directory scan is per format: *.conversation.json)
python scripts/import_transcript.py ~/.lmstudio/conversations/ --format lm-studio-chat
# ChatGPT data export — the CLI fans out a whole zip, one job per conversation
python scripts/import_transcript.py my-chatgpt-export.zip --format chatgpt-export
# env: DOKKAEBI_API (default http://127.0.0.1:8100) · DOKKAEBI_TOKEN or DOKKAEBI_USERNAME/--user
```

## Notes & limits

- **Secrets:** tool args and results land verbatim in events — the same
  redaction-at-read caveat as live logs (see the seed "Redaction pass" job).
  Transcripts are *more* likely than hand-written logs to contain pasted
  credentials; scrub before import if unsure.
- **Tokens/cost:** deliberately not imported from transcripts — per-record usage
  numbers include context replay, and summing them would overstate reality
  (limitation #7). Exact numbers come from the P4 gateway phase.
- **v1 scope:** Claude Code — main-line records only (subagent sidechain folders
  not followed); LM Studio — conversation text only (no tool/plugin steps, no
  attachments/`clientInput`); ChatGPT — visible user/assistant turns on the current
  branch only. None of the formats import diffs or file snapshots, and `thinking`
  content is never stored.
