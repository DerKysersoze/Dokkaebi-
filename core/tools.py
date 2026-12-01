"""Canonical tool names + descriptions — shared by the MCP server, the REST
/tools endpoint, and the docs, so every surface tells the same story."""

TOOLS = {
    "agent_register": (
        "Register (or update) an agent identity for this user. Returns agent_id, "
        "which you then pass to the job tools. Re-registering the same name updates it."
    ),
    "get_skill_md": (
        "Fetch the full Dokkaebi agent protocol (Markdown). Read it BEFORE your first "
        "job call — it defines the workflow (register → create → log → handoff → "
        "complete/fail), the unique-ID format, and the Compliance contract the server "
        "enforces (rejections carry a corrective hint — fix the call and resend). "
        "Returns {version, revision, updated, updated_by, source, content}. Also "
        "available as MCP resources: dokkaebi://skill.md (full text) and "
        "dokkaebi://skill/version (cheap JSON check)."
    ),
    "job_create": (
        "Start a job: declare what the agent is working on, optionally the repo/branch/base "
        "it touches, the project folder it belongs to (project — a human-defined container shown in "
        "the board's left rail; empty = falls back to repo, then Unsorted), and work_type when you know "
        "the kind of work (code | debug | research | writing | data | ops | review | support | planning | custom) — "
        "it drives the job card's badge, outcome line and facts; omit it and Dokkaebi infers one from your log. "
        "Returns job_id. Your MCP connection is already recorded automatically by the server; this job links to that session on the dashboard."
    ),
    "job_log": (
        "Append a typed event to the job's work log — call this AS YOU WORK: "
        "progress, decision, tool_call, artifact, error, note. The log is the source of "
        "truth for the dashboard timeline and for handoff context. Log the concrete facts of "
        "your workflow in `data` (snake_case keys, one-line values): e.g. root_cause/smoke_call "
        "for debugging, sources/findings for research, draft/words for writing, runs_ok/runs_failed "
        "for ops — the board card renders them directly."
    ),
    "job_message": (
        "Mirror one turn of the real conversation on the job's timeline (P2): role='user' for the human's prompt, "
        "role='assistant' for your own reply. Log the user's ask near-verbatim when work starts and a short assistant "
        "line when you finish or change direction — this is what makes sessions readable end-to-end on the dashboard "
        "(the conversation lane) and searchable ('what did the user ask?'). It does NOT count as work: use job_log for "
        "progress, decisions and tool calls."
    ),
    "job_status": (
        "Update job state: status (active|paused), progress 0-100, and cumulative "
        "token/cost counters (report running totals)."
    ),
    "job_handoff": (
        "Checkpoint when your context window is filling up or you are stopping: freezes "
        "context.md + diff into a versioned handoff so the next agent (any model) can "
        "resume. If context_md is empty, Dokkaebi drafts one from your event log."
    ),
    "job_complete": "Mark the job complete (optionally attaching the final diff). Triggers the final digest.",
    "job_fail": "Mark the job failed with a reason. Triggers the final digest.",
    "job_list": "List your jobs with status, progress, digest headline, and last activity.",
    "context_get": (
        "Resume surface: latest context.md, latest diff, recent events, code-change review "
        "state, and the handoff chain. Write context.md into the repo, verify the diff, "
        "then continue."
    ),
    "context_search": (
        "Search (text + semantic) across the work log of your jobs, with attribution "
        "(user → agent → job → event) and match kind + score per hit."
    ),
    "query_ask": (
        "Ask a natural-language question about your agents' work, e.g. 'what did scout do "
        "about the retry jitter?'. Returns a concise answer grounded in the work log, the "
        "model that produced it, and the cited sources (job + event)."
    ),
    "code_propose": (
        "Propose a code change (unified git diff) for in-house review — Dokkaebi's own "
        "PR object. A user reviews it in the dashboard; check the outcome with code_status."
    ),
    "code_status": (
        "Review state (ready | changes_requested | approved | rejected | closed) and "
        "comments for your latest code change on this job."
    ),
    "report_requests_pending": (
        "List pending AI-summary report requests for your workspace, newest first — "
        "report_feed rows in state requested|in_progress (the feed is per-project; "
        "this is the workspace-wide 'find the work' path). Optional agent_id filter = "
        "only requests whose pre-created producing job is filed to that agent. "
        "When non-empty: pick the newest and run report_request_get on it."
    ),
    "report_request_get": (
        "Fetch one report request for the summarizing agent: the project's archived "
        "ludicrous full record (bounded — record_truncated flags a prefix), the "
        "user-selected timeframe, the PRE-CREATED producing job (log work into it "
        "with job_log — never create a duplicate job), and the contract. "
        "Reading CLAIMS the request (requested → in_progress, shown in-flight on the feed). "
        "Foreign/unknown request ids 404; only requested|in_progress can be worked."
    ),
    "report_feed_submit": (
        "TERMINAL step of the report loop: feed your summary into the report feed "
        "(headline ≤ 300 chars, optional details dict) and close the producing job in "
        "ONE call — do NOT then call job_complete (the job is closed by this; a second "
        "close 409s). Log at least one work event into the producing job FIRST — an open "
        "job with zero logged work cannot be closed (409, self-correcting: job_log, then "
        "retry). Stamps model + tokens/cost on the feed entry; foreign id 404, already "
        "fed 409, oversized headline/details 422 naming the cap."
    ),
}
