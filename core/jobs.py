"""Job lifecycle: creation, events, status transitions, handoff/complete/fail."""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from . import models as m
from . import workflows as wf
from .schemas import Handoff, JobClose, JobCreate, JobFail, JobLog, JobMessage, JobStatusUpdate
from .agents import _agent_for_user
from .common import Forbidden
from .common import MESSAGE_ROLES
from .common import NotFound
from .common import ServiceError
from .common import _check_project_name
from .common import _now
from .helpers import _enqueue
from .helpers import _latest_code_change
from .helpers import _template_context_md
from .helpers import _template_digest
from .helpers import _truncate_diff

def create_job(db: Session, user: m.User, p: JobCreate) -> m.Job:
    agent = _agent_for_user(db, p.agent_id, user)
    if not p.task.strip():
        raise ServiceError(400, "task required")
    work_type = (p.work_type or "").strip()
    if work_type and work_type not in wf.WORKFLOWS:
        raise ServiceError(400, f"work_type must be one of: {', '.join(wf.WORKFLOW_KEYS)}")
    project = _check_project_name(p.project)
    if project:
        # Swarm v2 (docs/swarm-v2.md): delivered projects are LOCKED — no new
        # work is filed into them (human-only state; the UI hides the option too).
        locked = db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == project, m.Project.delivered.is_(True)))
        if locked is not None:
            raise ServiceError(409, f"project {project!r} is delivered (locked) — restore it before filing new work into it")
    job = m.Job(
        user_id=user.id,
        agent_id=agent.id,
        task=p.task.strip(),
        repo=p.repo,
        branch=p.branch,
        base_sha=p.base_sha,
        work_type=work_type or None,
        project=project or None,
        tags=p.tags,
        meta=p.meta,
    )
    db.add(job)
    db.flush()
    _append_event(
        db, job, "system",
        f"Job created by agent '{agent.name}' ({agent.provider}:{agent.model or 'unknown'})",
        {"task": job.task, "repo": job.repo, "branch": job.branch},
    )
    return job

def _job_for_user(db: Session, job_id: str, user: m.User) -> m.Job:
    job = db.get(m.Job, job_id)
    if job is None:
        raise NotFound("job")
    if job.user_id != user.id:
        raise Forbidden("job")
    return job

EMBED_BATCH_SIZE = 50

def _enqueue_embed(db: Session, event_id: int) -> None:
    """Coalesce embed jobs into one queue row per batch of events (was: one row per event).

    Iterates pending batch rows oldest-first and merges the event into the first row that
    has room and doesn't already contain it; otherwise creates a fresh row. The atomic
    UPDATE only applies while the row is still pending — if the worker has claimed it
    meanwhile, we fall through to the next candidate (no lost or doubled events either way).
    Digest enqueues are unchanged (one per job close/handoff)."""
    rows = db.execute(
        select(m.WorkerJob.id, m.WorkerJob.payload)
        .where(m.WorkerJob.kind == "embed", m.WorkerJob.status == "pending")
        .order_by(m.WorkerJob.id)
    ).all()
    for rid, payload in rows:
        event_ids = list((payload or {}).get("event_ids", []))
        if event_id in event_ids:
            return  # already enqueued — don't double-enqueue
        if len(event_ids) >= EMBED_BATCH_SIZE:
            continue  # full batch — try the next one
        new_payload = {**dict(payload or {}), "event_ids": [*event_ids, event_id]}
        result = db.execute(
            update(m.WorkerJob)
            .where(m.WorkerJob.id == rid, m.WorkerJob.status == "pending")
            .values(payload=new_payload)
        )
        if result.rowcount:
            return  # merged into the batch row — done
        # else: worker claimed it meanwhile — try the next candidate
    _enqueue(db, "embed", {"event_ids": [event_id]})

def _append_event(db: Session, job: m.Job, type_: str, text_: str, data: dict | None = None) -> m.Event:
    seq = db.scalar(select(func.max(m.Event.seq)).where(m.Event.job_id == job.id)) or 0
    event = m.Event(job_id=job.id, seq=int(seq) + 1, type=type_, text=text_, data=data)
    db.add(event)
    db.flush()
    job.updated_at = _now()
    # Keep the card's phase fingerprint current (amortized O(1); docs/workflow-job-cards.md).
    # `message` events are conversation mirrors — context, not work shape — so they never
    # bump the fingerprint (P2; web/lib/phases.ts filters them out to match).
    if type_ != "message":
        if int(seq) + 1 == 1:
            kind = "intake"  # the job-creation system event opens the stream
        else:
            kinds = {e["kind"] for e in (job.fingerprint or [])}
            kind = wf.classify_event(type_, False, bool(kinds & wf.WORKISH_KINDS))
        job.fingerprint = wf.bump_fingerprint(job.fingerprint, kind)
    # Async semantic index — coalesced into one queue row per batch of events instead of
    # one row per event (the worker processes a batch in a single pass). The atomic UPDATE
    # only applies while the row is still pending; if the worker has claimed it meanwhile,
    # we fall through and create a fresh row — no lost or doubled events either way.
    _enqueue_embed(db, event.id)
    return event

def log_event(db: Session, user: m.User, p: JobLog) -> m.Event:
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    if not p.text.strip() and not p.data:
        raise ServiceError(400, "event needs text or data")
    return _append_event(db, job, p.type, p.text.strip() or "(structured event)", p.data)

def log_message(db: Session, user: m.User, p: JobMessage) -> m.Event:
    """P2 conversation mirror (docs/session-capture.md): one turn of the real exchange —
    the user's prompt or an assistant reply. Lands on the job timeline as a `message`
    event and flows into search/embeddings/handoff context, but is deliberately kept out
    of the workflow-shape fingerprint so chatty sessions don't distort the card."""
    if p.role not in MESSAGE_ROLES:
        raise ServiceError(400, f"role must be one of {MESSAGE_ROLES}")
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    text_ = (p.text or "").strip()
    if not text_:
        raise ServiceError(400, "message needs text")
    return _append_event(db, job, "message", text_, {"role": p.role})

def update_status(db: Session, user: m.User, job_id: str, p: JobStatusUpdate) -> m.Job:
    job = _job_for_user(db, job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    if p.status is not None and p.status not in ("active", "paused"):
        raise ServiceError(400, "use /handoff, /complete or /fail for handoff/completed/failed states")
    if p.status is not None:
        job.status = p.status
    if p.progress is not None:
        job.progress = p.progress
    if p.tokens_in is not None:
        job.tokens_in = p.tokens_in
    if p.tokens_out is not None:
        job.tokens_out = p.tokens_out
    if p.cost_usd is not None:
        job.cost_usd = p.cost_usd
    job.updated_at = _now()
    return job

def handoff(db: Session, user: m.User, p: Handoff) -> m.ContextSnapshot:
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")

    version = int(db.scalar(select(func.count(m.ContextSnapshot.id)).where(m.ContextSnapshot.job_id == job.id)) or 0) + 1
    context_md = (p.context_md or "").strip() or _template_context_md(db, job, p.summary_note)
    diff = (p.diff or "").strip()
    if not diff:
        change = _latest_code_change(db, job)
        if change is not None:
            diff = change.diff
    diff, truncated = _truncate_diff(diff)

    snap = m.ContextSnapshot(
        job_id=job.id, version=version, context_md=context_md,
        diff=diff, diff_truncated=truncated, created_by=user.username,
    )
    db.add(snap)
    db.flush()

    headline, details = _template_digest(db, job)
    summary = m.Summary(job_id=job.id, scope="handoff", headline=headline, details=details, model="template")
    db.add(summary)
    db.flush()

    job.status = "handoff"
    job.updated_at = _now()
    _append_event(db, job, "handoff", f"Context handoff v{version} saved by {user.username}", {"version": version, "summary_id": summary.id})
    _enqueue(db, "digest", {"job_id": job.id, "scope": "handoff", "summary_id": summary.id})
    return snap

def complete_job(db: Session, user: m.User, p: JobClose, *, manual: bool = False) -> m.Job:
    """Close the job as completed. `manual` = channel of the close (audit actor,
    goal 1, 2026-11-27): True for the detail-view **Close job** card (a human
    override for orphaned / long-running jobs, server/routers/jobs.py); False for
    the agent MCP `job_complete` and importer-driven closes. Both authenticate as
    the SAME principal, so the channel flag is what makes the human override
    distinguishable in the append-only trail; `actor` is always the principal."""
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    if p.diff.strip():
        diff, truncated = _truncate_diff(p.diff)
        _append_event(db, job, "artifact", "Final diff attached", {"diff": diff, "diff_truncated": truncated})
    job.status = "completed"
    job.progress = 100
    job.finished_at = _now()

    headline, details = _template_digest(db, job)
    summary = m.Summary(job_id=job.id, scope="final", headline=headline, details=details, model="template")
    db.add(summary)
    db.flush()
    _append_event(db, job, "system", ("Completed. " + (p.summary_note or "")).strip(),
                  {"manual": manual, "actor": user.username})
    job.fingerprint = wf.mark_result(job.fingerprint)  # the close reads as the Result phase
    _enqueue(db, "digest", {"job_id": job.id, "scope": "final", "summary_id": summary.id})
    return job

def fail_job(db: Session, user: m.User, p: JobFail, *, manual: bool = False) -> m.Job:
    """Close the job as failed. `manual` has the same audit semantics as in
    complete_job (human Close-job card = True; MCP / importer = False)."""
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    job.status = "failed"
    job.finished_at = _now()
    _append_event(db, job, "error", p.reason.strip() or "Job failed",
                  {"manual": manual, "actor": user.username})
    job.fingerprint = wf.mark_result(job.fingerprint)  # a failed close still reads as the Result

    headline, details = _template_digest(db, job)
    headline = f"FAILED: {(p.reason or 'job failed').strip()[:120]}"
    summary = m.Summary(job_id=job.id, scope="final", headline=headline, details=details, model="template")
    db.add(summary)
    db.flush()
    _enqueue(db, "digest", {"job_id": job.id, "scope": "final", "summary_id": summary.id})
    return job
