"""Admin console rollups and token management."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import models as m
from .config import is_postgres
from .auth_users import _issue_token
from .auth_users import token_expires_at
from .common import Forbidden
from .common import NotFound
from .common import ServiceError
from .common import _now

def _count(db: Session, model, *conds) -> int:
    stmt = select(func.count()).select_from(model)
    for c in conds:
        stmt = stmt.where(c)
    return int(db.scalar(stmt) or 0)

def list_token_views(db: Session, user) -> list[dict]:
    """This workspace's tokens (keys are stored hashed — the console shows metadata
    only). Each row names WHO it was issued to: `user:<username>` for workspace
    tokens, `agent:<agent_name>` for short-lived agent tokens (Option B)."""
    rows = db.scalars(
        select(m.Token).where(m.Token.user_id == user.id).order_by(m.Token.created_at.desc(), m.Token.id.desc())
    ).all()
    out = []
    for t in rows:
        agent_name = None
        if (t.subject_type or "user") == "agent" and t.subject_id:
            a = db.get(m.Agent, t.subject_id)
            agent_name = a.name if a is not None else None
        if (t.subject_type or "user") == "agent":
            subject = f"agent:{agent_name or t.subject_id or 'unknown'}"
        else:
            subject = f"user:{getattr(user, 'username', '')}"
        out.append(
            {
                "id": t.id,
                "created_at": t.created_at,
                "last_used_at": t.last_used_at,
                "subject": subject,
                "agent_name": agent_name,
                "expires_at": t.expires_at,
            }
        )
    return out

def create_user_token(db: Session, user) -> str:
    """ROTATE the workspace token (one live token per user): every existing row
    goes, one fresh TTL-bound token is issued. The raw key is returned exactly
    once. The self-lockout guard on `revoke_token` still blocks deleting the last
    credential without this."""
    from .auth_users import _purge_user_tokens

    _purge_user_tokens(db, user.id)
    return _issue_token(db, user, expires_at=token_expires_at(db))

def revoke_token(db: Session, user, token_id: str) -> None:
    """Revoke one of this workspace's tokens. Self-lockout guard: the last valid
    credential can't be deleted — issue a replacement first.

    `user` may be an AuthUser stub (routes); the legacy-column bookkeeping must
    happen on the real row."""
    tok = db.get(m.Token, token_id)
    if tok is None:
        raise NotFound("token")
    if tok.user_id != user.id:
        raise Forbidden("token")
    owner = user if isinstance(user, m.User) else db.get(m.User, user.id)
    remaining = _count(db, m.Token, m.Token.user_id == user.id, m.Token.id != tok.id)
    legacy_hash = (getattr(owner, "key_hash", None) or "")
    if remaining == 0 and bool(legacy_hash.strip()) and legacy_hash == tok.key_hash:
        raise ServiceError(409, "this is your last valid credential — issue a new token first")
    db.delete(tok)
    if owner is not None and (owner.key_hash or "") == tok.key_hash:
        # keep the legacy column pointing at a live key (or clear it → nothing left matches)
        nxt = db.scalars(
            select(m.Token).where(m.Token.user_id == user.id).order_by(m.Token.created_at.desc(), m.Token.id.desc())
        ).first()
        owner.key_hash = nxt.key_hash if nxt is not None else ""

def overview_rollup(db: Session, user) -> dict:
    """The console's Status section: store backend + workspace rollups + queue depth."""
    return {
        "db_backend": "postgres" if is_postgres() else "sqlite",
        "counts": {
            "users_total": _count(db, m.User),
            "agents": _count(db, m.Agent, m.Agent.user_id == user.id),
            "jobs": _count(db, m.Job, m.Job.user_id == user.id),
            "sessions_visible": _count(db, m.MCPSession, m.MCPSession.user_id == user.id, m.MCPSession.hidden.is_(False)),
        },
        "worker_queue": {
            "pending": _count(db, m.WorkerJob, m.WorkerJob.status == "pending"),
            "failed": _count(db, m.WorkerJob, m.WorkerJob.status == "failed"),
        },
    }
