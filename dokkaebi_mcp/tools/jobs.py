"""Job lifecycle tools — create/log/message/status/handoff/complete/fail/list.

Enum contract (docs/MCP_guardrails-plan.md Part 0.3, decided 2026-11-25): the
`Literal` annotations below become a JSON-schema `enum` in `tools/list`, so a model
sees the allowed values BEFORE guessing. There is deliberately NO alias mapping
(`work` → `progress` etc.) — an invented value fails once with a readable message
and the agent resends correctly.
"""

from typing import Literal, Optional

from ..instance import mcp
from ..runtime import _run
from ..tracker import current_session_key, tracker

from core import schemas as s
from core import service
from core.tools import TOOLS

# Public event types an agent may WRITE. `system` / `handoff` / `message` are
# server-written and intentionally not in this list.
EventKind = Literal["progress", "decision", "tool_call", "artifact", "error", "note"]
MessageRole = Literal["user", "assistant"]
StatusFilter = Literal["active", "paused", "handoff", "completed", "failed"]
WorkType = Literal[
    "code", "debug", "research", "writing", "data",
    "ops", "review", "support", "planning", "custom",
]

@mcp.tool(name="job_create", description=TOOLS["job_create"])
def job_create(
    agent_id: str,
    task: str,
    repo: str = "",
    branch: str = "",
    base_sha: str = "",
    project: str = "",
    work_type: Optional[WorkType] = None,
    tags: list[str] = [],
    meta: dict = {},
) -> dict:
    def fn(db, user):
        job = service.create_job(db, user, s.JobCreate(agent_id=agent_id, task=task, repo=repo, branch=branch, base_sha=base_sha, project=project, work_type=work_type or "", tags=tags, meta=meta))
        key = current_session_key.get()
        sid = tracker.session_id_for(key) if key is not None else None
        if sid is not None:
            service.link_session_job(db, sid, job.id, user_id=user.id)  # same transaction as the job write
        return {"job_id": job.id, "status": job.status, "created_at": str(job.created_at)}

    return _run(fn)

@mcp.tool(name="job_log", description=TOOLS["job_log"])
def job_log(job_id: str, text: str, type: EventKind = "progress", data: dict = {}) -> dict:
    def fn(db, user):
        event = service.log_event(db, user, s.JobLog(job_id=job_id, type=type, text=text, data=data))
        return {"seq": event.seq, "type": event.type, "at": str(event.created_at)}

    return _run(fn)

@mcp.tool(name="job_message", description=TOOLS["job_message"])
def job_message(job_id: str, role: MessageRole = "user", text: str = "") -> dict:
    def fn(db, user):
        event = service.log_message(db, user, s.JobMessage(job_id=job_id, role=role, text=text))
        return {"seq": event.seq, "type": event.type, "at": str(event.created_at)}

    return _run(fn)

@mcp.tool(name="job_status", description=TOOLS["job_status"])
def job_status(
    job_id: str,
    status: Optional[Literal["active", "paused"]] = None,
    progress: Optional[int] = None,
    tokens_in: Optional[int] = None,
    tokens_out: Optional[int] = None,
    cost_usd: Optional[float] = None,
) -> dict:
    def fn(db, user):
        job = service.update_status(
            db, user, job_id,
            s.JobStatusUpdate(status=status, progress=progress, tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost_usd),
        )
        return {"status": job.status, "progress": job.progress}

    return _run(fn)

@mcp.tool(name="job_handoff", description=TOOLS["job_handoff"])
def job_handoff(job_id: str, context_md: str = "", diff: str = "", summary_note: str = "") -> dict:
    def fn(db, user):
        snap = service.handoff(db, user, s.Handoff(job_id=job_id, context_md=context_md, diff=diff, summary_note=summary_note))
        return {"version": snap.version, "snapshot_id": snap.id, "diff_truncated": snap.diff_truncated}

    return _run(fn)

@mcp.tool(name="job_complete", description=TOOLS["job_complete"])
def job_complete(job_id: str, summary_note: str = "", diff: str = "") -> dict:
    def fn(db, user):
        # Agent close channel: the close event is stamped manual=False + actor
        # (the human detail-view Close-job card goes through the REST router with
        # manual=True — same service, distinguishable in the audit trail).
        job = service.complete_job(db, user, s.JobClose(job_id=job_id, summary_note=summary_note, diff=diff))
        return {"status": job.status}

    return _run(fn)

@mcp.tool(name="job_fail", description=TOOLS["job_fail"])
def job_fail(job_id: str, reason: str = "") -> dict:
    def fn(db, user):
        # Agent close channel (manual=False; see job_complete).
        job = service.fail_job(db, user, s.JobFail(job_id=job_id, reason=reason))
        return {"status": job.status}

    return _run(fn)

@mcp.tool(name="job_list", description=TOOLS["job_list"])
def job_list(status: Optional[StatusFilter] = None, agent_id: str = "", limit: int = 50) -> dict:
    def fn(db, user):
        return {"jobs": service.list_jobs(db, user, status=status or None, agent_id=agent_id or None, limit=limit)}

    return _run(fn)
