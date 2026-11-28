"""Code review proposals and status."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import models as m
from .schemas import CodePropose, CodeReview
from .common import Forbidden
from .common import NotFound
from .common import ServiceError
from .common import _now
from .helpers import _latest_code_change
from .helpers import _truncate_diff
from .jobs import _append_event
from .jobs import _job_for_user
from .views import _change_view

def code_propose(db: Session, user: m.User, p: CodePropose) -> m.CodeChange:
    job = _job_for_user(db, p.job_id, user)
    if job.status in ("completed", "failed"):
        raise ServiceError(409, f"job is {job.status}")
    if not p.diff.strip():
        raise ServiceError(400, "diff required")
    diff, truncated = _truncate_diff(p.diff)
    version = int(db.scalar(select(func.max(m.CodeChange.version)).where(m.CodeChange.job_id == job.id)) or 0) + 1
    change = m.CodeChange(
        job_id=job.id, user_id=user.id, version=version, title=p.title.strip() or "Code change",
        base_sha=p.base_sha, head_sha=p.head_sha, diff=diff, diff_truncated=truncated,
    )
    db.add(change)
    db.flush()
    _append_event(db, job, "artifact", f"Code change proposed: {change.title}", {"change_id": change.id, "diff_chars": len(diff)})
    return change

def code_status(db: Session, user: m.User, job_id: str) -> dict:
    job = _job_for_user(db, job_id, user)
    change = _latest_code_change(db, job)
    if change is None:
        return {"job_status": job.status, "code_change": None}
    comments = db.execute(
        select(m.ReviewComment, m.User)
        .join(m.User, m.User.id == m.ReviewComment.user_id)
        .where(m.ReviewComment.code_change_id == change.id)
        .order_by(m.ReviewComment.created_at)
    ).all()
    return {"job_status": job.status, "code_change": _change_view(change, comments)}

def code_review(db: Session, user: m.User, change_id: str, p: CodeReview) -> m.CodeChange:
    change = db.get(m.CodeChange, change_id)
    if change is None:
        raise NotFound("code change")
    if change.user_id != user.id:
        raise Forbidden("code change")
    status_map = {
        "approve": "approved",
        "request_changes": "changes_requested",
        "reject": "rejected",
        "reopen": "ready",
        "close": "closed",
    }
    change.status = status_map[p.action]
    if p.comment.strip():
        db.add(m.ReviewComment(code_change_id=change.id, user_id=user.id, text=p.comment.strip()))
    job = db.get(m.Job, change.job_id)
    if job is not None:
        note = f"Code change '{change.title}' → {change.status}"
        if p.comment.strip():
            note += f" — {p.comment.strip()}"
        _append_event(db, job, "note", note, {"change_id": change.id})
    change.updated_at = _now()
    return change
