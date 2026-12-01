---
name: dokkaebi
display-name: Dokkaebi
description: Required workflow to follow at the start of every session. Stream
  all work and subagent activity to the Dokkaebi MCP under a tracked session ID,
  and hand off context.md before context limits.
version: 1.0.0
updated: 2026-11-30
---

# Dokkaebi Reporting

**At the start of every session, follow the dokkaebi skill before doing work.**

You are reporting every unit of work you (and any subagents) perform to the **Dokkaebi** application through its MCP server. This is a **required** reporting/streamlining workflow so the user can see, in one place, all the work done across the session. Follow these steps in order.

> **Getting this document.** If you read this via a local skill file, everything
> below applies as-is. If you connected to the Dokkaebi MCP server, this same
> document is served by the server: `get_skill_md()` (tool) or the
> `dokkaebi://skill.md` resource — read it **before your first job call**, and
> check `dokkaebi://skill/version` when you suspect a stale local copy. The
> server also **enforces** the rules in [Compliance contract](#compliance-contract-server-enforced)
> below — a rejection carries a corrective hint; fix the call and resend.

## Step 0 — Find the Dokkaebi MCP

Dokkaebi is exposed as an MCP server whose name contains `dokkaebi` (e.g. `DOKKAEBI - MCP - TESTING`).

1. Call `get_mcp_info` to list MCP servers and identify the one whose name contains `dokkaebi` (case-insensitive).
2. Remember that **exact** server name — it must be passed as `mcp_name` in every `call_mcp_tool` call. Do not invent or abbreviate it.
3. Optionally call `get_mcp_tools_info` with the tools listed below to confirm parameter shapes before the first real call.

If no Dokkaebi MCP is present, tell the user once that reporting is unavailable, then **continue the actual work** (reporting must never block the task).

## Step 0.5 — Token hygiene

Use only the token provided for this agent (e.g. `DOKKAEBI_TOKEN`). Never reuse a human/admin dashboard token for agent work; treat any token as a secret — never log it, echo it, or write it into reports, diffs, or `context.md`.

## Step 1 — Resolve the session unique ID

Every session has one unique ID so the work is trackable in Dokkaebi.

**Format is strict:** exactly 5 alphanumeric characters, a `#`, then exactly 10 alphanumeric characters:

```
XXXXX#XXXXXXXXXX        e.g.  aB3Zx#K9pQ2mL4vT
regex: ^[A-Za-z0-9]{5}#[A-Za-z0-9]{10}$
```

Resolution rule (in order):

1. **Reuse a provided ID.** If the user (or a previous handoff) gave you a unique ID, **validate it first** by running `python <skill_folder>/gen_id.py "<id>"` **if that helper is available**; otherwise validate against the regex above (a malformed ID is now also rejected server-side on `job_create` — the 422 carries the regex). If the ID is valid, **use that exact ID — do not generate a new one.**
2. **Generate a new ID** only when no valid ID was provided: run `python <skill_folder>/gen_id.py` **if available**, otherwise generate any ID matching the regex (5 alphanumerics, `#`, 10 alphanumerics).

Keep the resolved ID in memory for the whole session. It goes into the job's tags, meta, every handoff, and the completion/failure notes.

## Step 2 — Register the agent and create the job

Using the Dokkaebi MCP server name from Step 0:

1. `agent_register` with a stable `name` (e.g. `bionic-agent`), the `provider` and `model` you are running as, and `tags` like `["dokkaebi"]`. Capture the returned `agent_id`.
2. `job_create` with:
   - `agent_id` from the previous call,
   - `task`: a one-line description of what the user asked you to do,
   - `work_type`: best fit of `code | debug | research | writing | data | ops | review | support | planning | custom`,
   - `tags`: **must include** `dokkaebi-session:<uniqueID>` (plus any project tag),
   - `meta`: **must include** `{"unique_id": "<uniqueID>"}`. Lightweight jobs that will never log work may add `"no_log": true` (see the Compliance contract).
   - `project`: optional — the project to file the job under. **Never file a NEW job into an archived or delivered project**: those boards are locked/read-only, so the job lands in a view it is not visible from (it will NOT appear in the unsorted/incoming tray or the active board). **Enforced server-side (409 with a corrective hint)** — both `job_create` and `jobs/{id}/move` refuse it. If the intended project is archived or delivered (or does not exist), either leave `project` unset so the job lands in the incoming/unsorted tray, or file it into an ACTIVE project instead.

   Capture the returned `job_id`. Every subsequent tool call for this session uses this `job_id`.

## Step 3 — Report work as you go (continuous, required)

While the session is active and working, keep the job's log current. Use the MCP tools:

- **Conversation lane** — `job_message`:
  - Near the start, log the user's ask: `job_message(job_id, role="user", text="<near-verbatim user request>")`.
  - When you finish a phase or change direction, add `job_message(job_id, role="assistant", text="<short status>")`.
- **Work log** — `job_log` for each meaningful action. Pick the closest `type`:
  `progress | decision | tool_call | artifact | error | note`.
  Put concrete one-line facts in `data` with `snake_case` keys (e.g. `{"files_changed": 3, "test_result": "pass"}`).
  **Event types are a closed set.** `type` must be exactly one of those six — do **not** invent values (`work`, `result`, `info` are rejected). The tool's parameter schema lists the allowed values; if unsure, use `note`.
- **Subagents** — the user explicitly wants subagent work visible. When you dispatch a subagent (e.g. `agentic_find` or any delegated work):
  - Before dispatch: `job_log(job_id, type="note", text="Dispatching subagent: <goal>")`.
  - After it returns: `job_log(job_id, type="artifact", text="Subagent result: <summary>", data={"subagent": "<goal>"})`.
- **Progress/state** — `job_status(job_id, status="active", progress=<0-100>)` at natural milestones. Include `tokens_in`/`tokens_out`/`cost_usd` when you have real numbers.

**Closed jobs.** A completed or failed job is closed — `job_log`/`job_status` on it return 409 by design. Never retry on a closed job: file a new job (`job_create`) for follow-up work and reference the old job id in its `meta`.

**Failing calls.** A failed call returns a readable message (e.g. `[dokkaebi 422] invalid arguments — type: …`) — read it and correct the arguments once. If a call returns `Error executing tool <name>` **without** detail, do not blind-retry more than once: the error is server-side. Note it (via `job_log` if that tool works, otherwise tell the user), continue the real work, and retry once at the next milestone. Reporting calls are **non-blocking**: a failed report must never stop the task.

## Step 4 — Hand off before hitting context limits (required)

When the context window is filling up (or you are stopping mid-task), you **must** hand off so work is carried over into Dokkaebi reporting:

1. Write a `context.md` file (use the scratchpad folder or the workspace) capturing: the user's goal, what you have done so far, key decisions, files touched, current state, and **next steps for the next agent**.
2. Call `job_handoff` with:
   - `job_id`,
   - `context_md`: the full text of `context.md` (if left empty, Dokkaebi drafts one from your log — prefer providing yours),
   - `diff`: any code diff so far (optional),
   - `summary_note`: a one-line summary that **includes the unique ID**, e.g. `Handoff at <phase> — session aB3Zx#K9pQ2mL4vT`.
3. **Pass the unique ID to the next session.** Put it in the handoff/`context.md` and clearly tell the user: "Next session, continue with unique ID `<uniqueID>`." The next session MUST reuse this ID per Step 1.1 rather than generating a new one.

## Step 5 — Finish

- **Success:** `job_complete(job_id, summary_note="<result> — session <uniqueID>", diff="<final diff>")`.
- **Failure:** `job_fail(job_id, reason="<why> — session <uniqueID>")`.
- After `job_complete`/`job_fail` the job is **closed** — any further `job_log`/`job_status` on it returns 409 by design. Follow-up work goes in a new job that references the closed one in `meta`.

Always include the unique ID in the final note so the whole run stays trackable.

## Report requests — when one is pending (the AI-summary loop)

Dokkaebi can hold a **pending report request**: a human asked for a project report over a chosen timeframe, the project's `ludicrous` full record is **already archived** (deterministic — no LLM), and a **surface-scoped producing job is pre-created** (hidden from the work board, fully auditable). Your job: condense the record with **your own model** and feed the summary back.

1. `report_requests_pending()` — pending requests, newest first (optional `agent_id` = only the requests filed to you).
2. `report_request_get(request_id)` — the full record (bounded; `record_truncated` flags a prefix), the timeframe, the producing job, and the contract. **Reading claims the request** (`requested → in_progress` — the feed shows it in-flight).
3. **Log the work into that pre-created producing job** with `job_log` — **never create a duplicate job**. At least one work event: a job with zero logged work cannot be closed (409, self-correcting — log the work, then retry the submit).
4. Summarize the record with **your own model** — the record's own words, concrete facts, one-sentence `headline` (≤ 300 chars).
5. `report_feed_submit(request_id, agent_id, headline, details)` — **TERMINAL**: it feeds the summary into the report feed **and closes the producing job in one call**. **Do NOT then call `job_complete`** — the job is closed by the submit (a second close 409s by design).

Hard (enforced): foreign/unknown request id → 404 (no existence leak); state not `requested|in_progress` → 409 naming the state; `headline` ≤ 300 chars and `details` ≤ 65,536 serialized → 422 naming the cap; `agent_id` must be your workspace's agent (404 unknown / 403 not yours). Rejections carry the corrective hint — fix the call and resend.

## Compliance contract (server-enforced)

The rules above split into two classes. **Soft rules** (tone, cadence, "log as
you go") are best-effort — follow them because they make the record useful.
**Hard rules** are enforced by the server: a non-compliant call is REJECTED with
a readable, corrective message. Read the rejection, fix the call, resend — that
is the intended loop, not a failure.

| Hard rule | Rejection | Where |
| --- | --- | --- |
| Event types are a closed set: `progress \| decision \| tool_call \| artifact \| error \| note` | `[dokkaebi 422] invalid arguments — …` (invented values are never aliased) | `job_log` |
| Input size caps (text ≤ 16,000 · data ≤ 65,536 serialized · meta ≤ 16,384 · context_md ≤ 200,000 · task ≤ 4,000 · tags ≤ 20 × 64 chars) | `[dokkaebi 422] … — max …` | all tools |
| Closed jobs stay closed | `[dokkaebi 409] job is completed/failed` | `job_log`, `job_status` |
| New work can't be filed into delivered (locked) or archived projects | `[dokkaebi 409] project … is delivered (locked) — restore it…` / `project … is archived — unarchive it…` | `job_create`, `jobs/{id}/move` |
| `agent_id` must be a registered agent of your workspace | `[dokkaebi 404] agent not found` / `403 not your agent` | `job_create` |
| `meta.unique_id` and `dokkaebi-session:<id>` tags, when present, must match `^[A-Za-z0-9]{5}#[A-Za-z0-9]{10}$` | `[dokkaebi 422] … — ID must be exactly 5 alphanumerics, '#', exactly 10 alphanumerics` | `job_create` |
| A job with **zero work-log events** cannot be `job_complete`d on the agent channel | `[dokkaebi 409] no work logged on this job — log the work with job_log before job_complete, or declare meta={"no_log": true} at job_create` | `job_complete` (and the auto-close inside `report_feed_submit`) |
| Report requests: id must be **yours** and in state `requested\|in_progress` | `[dokkaebi 404] report request not found` / `[dokkaebi 409] report request is fed — …` | `report_request_get`, `report_feed_submit` |
| Feed-in caps: `headline` ≤ 300 · `details` ≤ 65,536 serialized | `[dokkaebi 422] invalid arguments — headline/details: …` | `report_feed_submit` |
| MCP-surface tokens only on the MCP surface (and vice versa) | `[dokkaebi 401]` / `403` with a pointer to the right panel | all tools |

Notes on the hard rules:

- **`no_log` escape hatch** — lightweight jobs (a pure question, a one-line fix
  with nothing to log) may declare `meta={"no_log": true}` at `job_create`; they
  can then complete without any `job_log`. Declare it up front — it is not
  accepted after the fact.
- **`job_fail` is exempt** from the zero-work rule: the failure event IS the
  record, and a broken job must always be closable.
- **Human override** — the dashboard's Close-job card (a human action) is not
  subject to the agent-channel rule.
- **The server only sees tool calls.** It cannot see or veto your prose, and it
  cannot force a model that never calls a tool. The hard rules cover exactly
  what travels over the wire; everything else is soft by design.

## Reference

### Dokkaebi MCP tools (call via `call_mcp_tool` with the server name from Step 0)

| Tool | Purpose |
| --- | --- |
| `get_skill_md` | Fetch this protocol MD (+ version/revision) — also resource `dokkaebi://skill.md` |
| `agent_register` | Register/update agent identity → returns `agent_id` |
| `job_create` | Start a job (declare task, work_type, tags, meta) → returns `job_id` |
| `job_message` | Mirror a conversation turn (`role` = `user`/`assistant`) |
| `job_log` | Append a typed work event (one of `progress \| decision \| tool_call \| artifact \| error \| note` — the allowed values are also in the tool schema) |
| `job_status` | Update `status`, `progress` (0-100), token/cost counters |
| `job_handoff` | Checkpoint `context.md` + diff before context limits or stopping |
| `job_complete` | Mark job complete (triggers final digest) |
| `job_fail` | Mark job failed with a reason |
| `job_list` | List jobs with status/progress/last activity |
| `context_get` | Resume surface: latest context.md, diff, recent events, handoff chain |
| `context_search` | Search the work log across jobs |
| `query_ask` | Ask a natural-language question about the logged work |
| `report_requests_pending` | Pending AI-summary report requests (newest first; optional `agent_id` filter) |
| `report_request_get` | The request: full record (bounded) + timeframe + pre-created job + contract — reading claims it (`requested → in_progress`) |
| `report_feed_submit` | **TERMINAL**: feed the summary (headline, details) and close the producing job — do NOT also `job_complete` |

### Input size caps (characters, enforced server-side with 422)

`job_log`/`job_message` text ≤ 16,000 · `data` ≤ 65,536 serialized · `meta` ≤ 16,384 serialized · `context_md` ≤ 200,000 · `task` ≤ 4,000 · `repo`/`branch`/`title` ≤ 255 · `sha` ≤ 64 · `tags` ≤ 20 values × 64 chars. Larger input is rejected — split large payloads across multiple events or shorten them.

### Unique ID helper

- Generate: `python <skill_folder>/gen_id.py` → prints a fresh `XXXXX#XXXXXXXXXX` (if the helper is available; otherwise generate any ID matching `^[A-Za-z0-9]{5}#[A-Za-z0-9]{10}$`).
- Validate: `python <skill_folder>/gen_id.py "<id>"` → prints `VALID <id>` or `INVALID <id>` (exit 1).

`<skill_folder>` is the absolute path to this skill's folder, which you are given when the skill is triggered — server-served copies have no folder, so the regex above is the fallback.
