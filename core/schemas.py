"""Pydantic request/response models — the single source of truth for API tool
schemas. Both the REST layer and the MCP layer expose these, and GET /api/v1/tools
publishes their JSON schemas so OpenAI function-calling (or any other) client can
generate its bindings from the live server."""

import json
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, field_validator

EventKind = Literal["system", "progress", "decision", "tool_call", "artifact", "error", "handoff", "note", "message"]
JobStatus = Literal["active", "paused", "handoff", "completed", "failed"]
ReviewAction = Literal["approve", "request_changes", "reject", "reopen", "close"]
# 2026-11-27 (user-approved): short/medium retired as redundant — new reports are
# detailed (stakeholder) or ludicrous (full structured record) only. Archived rows
# may still carry older levels; this Literal constrains NEW generation requests.
ProjectLevel = Literal["detailed", "ludicrous"]
ProjectWindow = Literal["1h", "1d", "1w", "1q"]

# Input size caps — CHARACTERS, not bytes (one emoji counts as 1 char).
# Approved 2026-11-25 (docs/MCP_guardrails-plan.md Part 1.2): every cap sits
# 12x-127x above the largest value ever logged in the live DB, so these stop
# accidents and floods, not normal work. SQLite enforces nothing at the column
# level — these app-layer caps ARE the guard.
NAME_MAX = 64              # agent name, username
REPO_BRANCH_MAX = 255      # jobs.repo / jobs.branch (String(255))
SHA_MAX = 64               # jobs.base_sha, code_changes shas (String(64))
TASK_MAX = 4_000
EVENT_TEXT_MAX = 16_000    # events.text
EVENT_DATA_MAX = 65_536    # events.data, JSON-serialized
META_MAX = 16_384          # jobs.meta, JSON-serialized
CONTEXT_MD_MAX = 200_000   # context_snapshots.context_md, imports
SUMMARY_NOTE_MAX = 4_000   # summary_note / reason lines
FEED_HEADLINE_MAX = 300    # report_feed.headline (report_feed_submit)
DIFF_MAX = 262_144         # same order as settings.diff_inline_max; _truncate_diff still applies
TAG_MAX = 64
TAG_COUNT_MAX = 20


def _json_char_size(v) -> int:
    try:
        return len(json.dumps(v, ensure_ascii=False))
    except TypeError:
        raise ValueError("must be JSON-serializable") from None


class AgentRegister(BaseModel):
    name: str = Field(max_length=NAME_MAX, description="Unique agent name within the user's workspace")
    provider: str = Field(default="custom", max_length=NAME_MAX, description="anthropic | openai | ollama | custom ...")
    model: str = Field(default="", max_length=128, description="Model identifier, e.g. claude-sonnet-4, gpt-4o, llama3.2:3b")
    tags: list[Annotated[str, Field(max_length=TAG_MAX)]] = Field(default_factory=list, max_length=TAG_COUNT_MAX)


class JobCreate(BaseModel):
    agent_id: str
    task: str = Field(max_length=TASK_MAX, description="What the agent is being asked to do")
    repo: str = Field(default="", max_length=REPO_BRANCH_MAX)
    branch: str = Field(default="", max_length=REPO_BRANCH_MAX)
    base_sha: str = Field(default="", max_length=SHA_MAX)
    work_type: str = Field(
        default="",
        description="Kind of work: code | debug | research | writing | data | ops | review | support | planning | custom. "
        "Empty = Dokkaebi infers it from your event log. Drives the job card's badge, outcome line and facts.",
    )
    project: str = Field(
        default="",
        description="Project folder (container) this job belongs to — shown in the board's left rail. "
        "Empty = falls back to the repo, then Unsorted. Reserved name 'unsorted' is rejected.",
    )
    tags: list[Annotated[str, Field(max_length=TAG_MAX)]] = Field(default_factory=list, max_length=TAG_COUNT_MAX)
    meta: dict = Field(default_factory=dict)

    @field_validator("meta")
    @classmethod
    def _meta_cap(cls, v):
        if v and _json_char_size(v) > META_MAX:
            raise ValueError(f"meta is too large — max {META_MAX:,} characters serialized")
        return v


class MoveProject(BaseModel):
    """Move a job / orphan session into (or out of) a project folder."""

    project: str = Field(
        default="", max_length=120,
        description="Target folder name. Empty string clears the assignment "
        "(job falls back to repo, then Unsorted; session returns to Unsorted).",
    )


class JobLog(BaseModel):
    job_id: str
    type: EventKind = "progress"
    text: str = Field(max_length=EVENT_TEXT_MAX)
    data: dict = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def _data_cap(cls, v):
        if v and _json_char_size(v) > EVENT_DATA_MAX:
            raise ValueError(f"data is too large — max {EVENT_DATA_MAX:,} characters serialized")
        return v


class JobMessage(BaseModel):
    """P2 conversation mirror (docs/session-capture.md): one turn of the real
    exchange — the user's prompt or an assistant reply. Stored as a `message`
    event; searchable and embedded like any other, but excluded from the
    workflow-shape fingerprint so chatty sessions don't distort the card."""

    job_id: str
    role: Literal["user", "assistant"] = Field(description="who said it — mirror the real exchange")
    text: str = Field(max_length=EVENT_TEXT_MAX, description="the prompt or turn, verbatim (trimmed server-side)")


class WorklogImport(BaseModel):
    """P3 MD work-log import (docs/md-worklog-format.md): the no-MCP path for
    clients that can write files but not call tools. `content` is the file's
    text; `source_file` is display provenance only (never read server-side)."""

    content: str = Field(min_length=1, max_length=CONTEXT_MD_MAX, description="Full text of the .md work-log file")
    source_file: str = Field(
        default="",
        description="File name or path as written by the client — provenance on the job card. "
        "Also the stable re-import identity when frontmatter has no session_id.",
    )


class TranscriptImport(BaseModel):
    """P5 native transcript import (docs/session-capture.md; the record→event
mapping lives in docs/transcript-importers.md). `content` is the raw export text;
known formats are registered in core/transcripts.py."""

    format: Literal["claude-code-jsonl", "lm-studio-chat", "chatgpt-export"] = Field(
        description="Transcript flavor. claude-code-jsonl = Claude Code session files "
        "(~/.claude/projects/<project>/<session>.jsonl); "
        "lm-studio-chat = LM Studio conversation JSON (<epoch-ms>.conversation.json); "
        "chatgpt-export = ONE ChatGPT exported conversation object (conversations.json element — "
        "the CLI fans out whole .zip exports)"
    )
    content: str = Field(min_length=1, max_length=CONTEXT_MD_MAX, description="Full text of the transcript file")
    source_file: str = Field(
        default="",
        description="File name or path as written by the client — provenance on the job card. "
        "Also the stable re-import identity when the export carries no session id.",
    )


class ProjectCreate(BaseModel):
    """Create a circle (project or mutual-swarm) — human-only (docs/swarm-v2.md R2/R3)."""

    name: str = Field(
        min_length=1,
        max_length=120,
        description="Project name (the folder). Reserved name 'unsorted' is rejected; 409 if it already exists in your workspace.",
    )
    kind: Literal["project", "mutual"] = Field(
        default="project",
        description="Container kind (docs/swarm-v2.md R3). 'project' = goal REQUIRED (human-set endstate). 'mutual' = mutual-swarm job bucket, NO goal (a goal is rejected).",
    )
    goal: str = Field(
        default="",
        max_length=4000,
        description="The endstate — what must be delivered for this project to count as done. REQUIRED for kind='project' (400 without); REJECTED for kind='mutual'. Human-set; recorded with who + when and kept in goal_history.",
    )
    work_type_allow: Optional[list[str]] = Field(
        default=None,
        description="Acceptable work types: code | debug | research | writing | data | ops | review | support | planning | custom. null/omitted = all types allowed.",
    )


class ProjectUpdate(BaseModel):
    """Update name (rename) and/or goal and/or work-type filter. Only fields
    PRESENT in the request body change — so 'work_type_allow: null' (all types)
    is a real change, while omitting the field leaves the filter untouched."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="New name — rename (item 1, docs/ui-qol-plan.md). Cascades the assignment key in one transaction (jobs.project + other projects' merged_into lineage); JobLink/ProjectMember/ProjectSummary use project_id FKs and are unaffected. The old name is kept in rename_history (goal_history pattern). 409 if the name is taken (exact match, same rule as create) or is the reserved 'unsorted'; 400 blank; 403 unless the renamer is the owner or a member; 404 unknown. new == current name is a no-op. Omit to leave unchanged.",
    )
    goal: Optional[str] = Field(
        default=None,
        max_length=4000,
        description="New goal text. Replaces the current one (the previous goal is kept in goal_history). v2 (Q5 locked): REPLACE-ABLE, NEVER CLEARABLE — an empty string is 400 (set a replacement). Omit to leave unchanged. Mutual-swarms have no goal (400).",
    )
    work_type_allow: Optional[list[str]] = Field(
        default=None,
        description="New allow-list of work types. null = all types. Omit to leave unchanged.",
    )


class MemberAdd(BaseModel):
    username: str = Field(min_length=1, max_length=64, description="Username to share the project with (must exist in the system).")


class SummarizeRequest(BaseModel):
    level: ProjectLevel = Field(
        description="Report depth — detailed (~600 words, stakeholder) | ludicrous (full structured record, no LLM). short/medium are no longer offered (retired 2026-11-27)."
    )
    window: ProjectWindow = Field(default="1w", description="Activity window for the report: 1h | 1d | 1w | 1q. Mutually exclusive with range_from/range_to (v2 custom ranges).")
    # Swarm v2 (docs/swarm-v2.md R1c): custom date range — ISO 8601, both or
    # neither, from < to, to <= now, span 1 minute .. 2 years. The row is then
    # stored with window="custom" + both bounds.
    range_from: Optional[str] = Field(default=None, description="Custom range start (ISO 8601). With range_to; exclusive with preset windows.")
    range_to: Optional[str] = Field(default=None, description="Custom range end (ISO 8601, <= now). With range_from; exclusive with preset windows.")


class AiSummaryRequest(BaseModel):
    """Reporting surface (docs/reporting-area-plan.md): open an AI-summary
    request. The timeframe is USER-SELECTED (decision 6) — smallest span 1 hour,
    max = all-time of project; preset buckets are not a v1 concept here."""

    range_from: str = Field(description="Range start (ISO 8601, e.g. 2026-11-24T09:00). Required.")
    range_to: str = Field(description="Range end (ISO 8601, <= now). Required.")
    agent_id: Optional[str] = Field(
        default=None,
        description="Producer agent (must be yours). Omit = your most recently used agent.",
    )


class ArchiveRequest(BaseModel):
    """Archive a circle (v2). Optional merge lineage: merged_into must be a
    same-kind circle on the active board (project->project, mutual->mutual)."""

    merged_into: Optional[str] = Field(
        default=None,
        max_length=120,
        description="If set, records this as a merge INTO that circle (same kind, active board) — the circle is archived with the 'merged into' lineage (who/when).",
    )


class RestoreRequest(BaseModel):
    """Mark a delivered project undelivered (v2) — a reason is REQUIRED and is
    recorded with who/when for accountability (min 5 chars)."""

    reason: str = Field(min_length=1, description="Why the delivered project is being reopened — recorded for accountability (min 5 chars).")


class JobStatusUpdate(BaseModel):
    status: Optional[JobStatus] = None
    progress: Optional[int] = Field(default=None, ge=0, le=100)
    tokens_in: Optional[int] = Field(default=None, ge=0)
    tokens_out: Optional[int] = Field(default=None, ge=0)
    cost_usd: Optional[float] = Field(default=None, ge=0)


class Handoff(BaseModel):
    job_id: str
    context_md: str = Field(default="", max_length=CONTEXT_MD_MAX, description="Agent-authored handoff document. Empty = Dokkaebi drafts one from the event log.")
    diff: str = Field(default="", max_length=DIFF_MAX, description="Unified diff of the work so far. Empty = reuse the latest code change.")
    summary_note: str = Field(default="", max_length=SUMMARY_NOTE_MAX)


class JobClose(BaseModel):
    job_id: str
    summary_note: str = Field(default="", max_length=SUMMARY_NOTE_MAX)
    diff: str = Field(default="", max_length=DIFF_MAX)


class JobFail(BaseModel):
    job_id: str
    reason: str = Field(default="", max_length=SUMMARY_NOTE_MAX)


class FeedSubmit(BaseModel):
    """Report feed-in (docs/reporting-area-plan.md §5, phase 2) — the agent's
    summary of the archived `ludicrous` record. The TERMINAL call of the
    report loop: the service also closes the producing job in the same
    transaction, so a successful feed-in never needs a follow-up job_complete."""

    request_id: str = Field(description="The report request id (from report_requests_pending / report_request_get)")
    agent_id: str = Field(description="Your registered agent id — attribution on the feed entry")
    headline: str = Field(
        min_length=1, max_length=FEED_HEADLINE_MAX,
        description="One-sentence summary of the timeframe — the feed's headline line",
    )
    details: dict = Field(
        default_factory=dict,
        description="Structured summary, e.g. {done, in_progress, next, risks} — empty = headline only",
    )

    @field_validator("details")
    @classmethod
    def _details_cap(cls, v):
        if v and _json_char_size(v) > EVENT_DATA_MAX:
            raise ValueError(f"details is too large — max {EVENT_DATA_MAX:,} characters serialized")
        return v


class ContextGet(BaseModel):
    job_id: str
    last_events: int = Field(default=50, ge=1, le=500)


class SearchParams(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    job_id: Optional[str] = None
    agent_id: Optional[str] = None
    type: Optional[EventKind] = None
    limit: int = Field(default=25, ge=1, le=200)


class AskParams(BaseModel):
    question: str = Field(
        max_length=1_000,
        description="Natural-language question about your agents' work, e.g. 'what did scout do about the retry jitter?'"
    )


class CodePropose(BaseModel):
    job_id: str
    title: str = Field(max_length=255)
    diff: str = Field(max_length=DIFF_MAX, description="Unified diff (git diff style)")
    base_sha: str = Field(default="", max_length=SHA_MAX)
    head_sha: str = Field(default="", max_length=SHA_MAX)


class CodeReview(BaseModel):
    action: ReviewAction
    comment: str = Field(default="", max_length=SUMMARY_NOTE_MAX)


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9._-]+$")


class UserRegister(BaseModel):
    """Invite-code registration (docs/mockups/invite-codes/README.md):
    username + password + one-time invite code minted by an admin."""

    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9._-]+$")
    # min_length=1: the deployment PASSWORD POLICY (core/invites.check_password_policy,
    # admin-settable, default min 8) is the single enforcement point — its 400 names
    # the active requirement (docs/auth-redesign-plan.md §5.4).
    password: str = Field(min_length=1, max_length=200, description="Stored as scrypt (core/invites.py) — never returned")
    invite_code: str = Field(min_length=12, max_length=64, description="One-time DOK-… code minted by an admin")


class UserLogin(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class ChangePassword(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    current_password: str = Field(min_length=1, max_length=200)
    # min_length=1: enforced by the deployment password policy (default min 8) —
    # the service 400 names the active requirement (docs/auth-redesign-plan.md §5.4).
    new_password: str = Field(min_length=1, max_length=200, description="Must satisfy the deployment password policy (default min 8)")


class ResetOtpCreate(BaseModel):
    """Admin mints a one-time password-reset code for a user (admin tier).
    `kill_live_tokens` (the admin's toggle, stored on the code row, default ON
    — Q4): when true the successful reset purges the user's live tokens (session
    + mcp — "compromise" semantics); when false their tokens keep working
    (tokens coexist — docs/auth-redesign-plan.md §3). The toggle is now a pure
    security invalidation, not a login workaround (the one-live-token 409 is
    gone — core/password_reset.py module docstring)."""

    kill_live_tokens: bool = True


class ResetPassword(BaseModel):
    """Redeem a one-time reset code on the login screen (public, username-
    scoped like /change-password): the code goes in the password field."""

    username: str = Field(min_length=1, max_length=64)
    otp: str = Field(min_length=8, max_length=64, description="One-time RST-… code minted by an admin")
    # min_length=1: enforced by the deployment password policy (default min 8) —
    # the service 400 names the active requirement (docs/auth-redesign-plan.md §5.4).
    new_password: str = Field(min_length=1, max_length=200, description="Must satisfy the deployment password policy (default min 8)")
