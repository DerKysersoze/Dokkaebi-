"""Job lifecycle routes — create/list/get, events, messages, status, handoff, complete, fail."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import models as m
from core import schemas as s
from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


@router.post("/api/v1/jobs", status_code=201)
def create_job(payload: s.JobCreate, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        job = service.create_job(db, user, payload)
        agent = db.get(m.Agent, job.agent_id)
        view = service._job_view(db, job, user, agent, service._last_summary(db, job), None, service._latest_code_change(db, job))
        view["handoff_count"] = 0
        return view

    return _with_session(run, user=user)

@router.get("/api/v1/jobs")
def list_jobs(
    status: str | None = None,
    agent_id: str | None = None,
    work_type: str | None = None,
    folder: str | None = None,
    limit: int = 50,
    user: AuthUser = Depends(user_dep),
) -> dict:
    with SessionLocal() as db:
        return {"jobs": service.list_jobs(db, user, status=status, agent_id=agent_id, work_type=work_type, folder=folder, limit=limit)}

@router.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str, after_seq: int = 0, limit: int = 200, user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return service.get_job(db, user, job_id, after_seq=after_seq, limit=limit)

@router.post("/api/v1/jobs/{job_id}/events")
def add_event(job_id: str, payload: s.JobLog, user: AuthUser = Depends(user_dep)) -> dict:
    if payload.job_id and payload.job_id != job_id:
        raise HTTPException(400, "job_id in body must match path")

    def run(db):
        event = service.log_event(db, user, s.JobLog(job_id=job_id, type=payload.type, text=payload.text, data=payload.data))
        return {"seq": event.seq, "type": event.type, "at": event.created_at}

    return _with_session(run, user=user)

@router.post("/api/v1/jobs/{job_id}/messages", status_code=201)
def add_message(job_id: str, payload: s.JobMessage, user: AuthUser = Depends(user_dep)) -> dict:
    """P2 conversation mirror (docs/session-capture.md): one user/assistant turn on the
    job's timeline. `message` events are context — searchable and embedded — but never
    count toward the workflow-shape fingerprint."""
    if payload.job_id and payload.job_id != job_id:
        raise HTTPException(400, "job_id in body must match path")

    def run(db):
        event = service.log_message(db, user, s.JobMessage(job_id=job_id, role=payload.role, text=payload.text))
        return {"seq": event.seq, "type": event.type, "at": event.created_at}

    return _with_session(run, user=user)

@router.patch("/api/v1/jobs/{job_id}/status")
def patch_status(job_id: str, payload: s.JobStatusUpdate, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        job = service.update_status(db, user, job_id, payload)
        return {"status": job.status, "progress": job.progress}

    return _with_session(run)

@router.post("/api/v1/jobs/{job_id}/move")
def move_job(job_id: str, payload: s.MoveProject, user: AuthUser = Depends(user_dep)) -> dict:
    """Sidebar action: move a job between project folders (docs/project-folders.md).
    `project: ""` clears the assignment — the job falls back to repo, then Unsorted."""

    def run(db):
        job = service.move_job(db, user, job_id, payload.project)
        agent = db.get(m.Agent, job.agent_id)
        view = service._job_view(
            db, job, user, agent,
            service._last_summary(db, job), None,
            service._latest_code_change(db, job),
        )
        return {"id": job.id, "project": view["project"], "folder": view["folder"]}

    # user=user — move appends no event row ("sorting the board is metadata, not
    # work"), so the ws tick is the ONLY signal other tabs get; without the wake
    # the change is invisible to every other client until an unrelated event fires.
    return _with_session(run, user=user)


@router.post("/api/v1/jobs/{job_id}/links/{name}", status_code=201)
def link_job(job_id: str, name: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Share a BUCKET job with a project bubble (docs/swarm-v2.md R3, Q1 locked):
    the job stays in its mutual-swarm bucket and a link is created — the bubble
    \u201cuses\u201d it. The job's home must be a mutual bucket (400 otherwise);
    the target must be a kind=project circle (400 if a mutual); delivered
    targets are locked (409). Idempotent — an existing link is returned as-is.

    Human-only: not exposed in the MCP toolset."""

    def run(db):
        l = service.link_job(db, user, job_id, name)
        return {
            "id": l.id,
            "job_id": l.job_id,
            "project": name,
            "linked_by": l.linked_by,
            "linked_at": l.linked_at,
        }

    return _with_session(run, user=user)


@router.delete("/api/v1/jobs/{job_id}/links/{name}", status_code=204)
def unlink_job(job_id: str, name: str, user: AuthUser = Depends(user_dep)) -> None:
    """Un-share: remove the bucket-job -> project link (the job stays in its
    bucket; its other links are untouched). 404 if no such link."""

    def run(db):
        service.unlink_job(db, user, job_id, name)
        return None

    return _with_session(run, user=user)

class HandoffBody(s.Handoff):
    """Body model: canonical s.Handoff caps minus job_id (path supplies it) —
    one source of truth for limits (docs/MCP_guardrails-plan.md Part 1.2)."""
    job_id: str = ""

@router.post("/api/v1/jobs/{job_id}/handoff")
def do_handoff(job_id: str, payload: HandoffBody, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        snap = service.handoff(db, user, s.Handoff(job_id=job_id, context_md=payload.context_md, diff=payload.diff, summary_note=payload.summary_note))
        return {"version": snap.version, "snapshot_id": snap.id, "diff_truncated": snap.diff_truncated}

    return _with_session(run, user=user)

class CompleteBody(s.JobClose):
    job_id: str = ""

@router.post("/api/v1/jobs/{job_id}/complete")
def do_complete(job_id: str, payload: CompleteBody, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        # Audit actor (goal 1): the REST close is the detail-view **Close job** card —
        # a human override for orphaned / long-running jobs — so the close event is
        # stamped manual=True + actor (the MCP job_complete path stays manual=False).
        job = service.complete_job(db, user, s.JobClose(job_id=job_id, summary_note=payload.summary_note, diff=payload.diff), manual=True)
        return {"status": job.status}

    return _with_session(run, user=user)

class FailBody(s.JobFail):
    job_id: str = ""

@router.post("/api/v1/jobs/{job_id}/fail")
def do_fail(job_id: str, payload: FailBody, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        # Same audit semantics as do_complete: human Close-job card → manual=True.
        job = service.fail_job(db, user, s.JobFail(job_id=job_id, reason=payload.reason), manual=True)
        return {"status": job.status}

    return _with_session(run, user=user)

@router.get("/api/v1/jobs/{job_id}/context")
def get_context(job_id: str, last_events: int = 50, user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return service.get_context(db, user, job_id, last_events=last_events)

@router.get("/api/v1/folders")
def list_folders(user: AuthUser = Depends(user_dep)) -> dict:
    """The left rail (docs/project-folders.md): every project folder with counts,
    Unsorted last. One pass over the user's jobs — orphan MCP sessions no longer
    count here; they live in the Admin console (/api/v1/admin/sessions)."""
    with SessionLocal() as db:
        return {"folders": service.folders_summary(db, user)}
