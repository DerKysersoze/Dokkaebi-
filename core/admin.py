"""Admin console rollups.

Token management moved (2026-11-29, docs/auth-redesign-plan.md):
- self-service MCP tokens (issue / list / revoke) → core/auth_users.py
  (`issue_mcp_token`, `list_mcp_tokens`, `revoke_mcp_token`);
- admin on-behalf revocation + audit → core/admin_users.py
  (`revoke_token_on_behalf`, `list_token_revocations`).
The rotation functions that lived here (`create_user_token`, `revoke_token`
with its self-lockout guard) were removed with the one-live-token rule
(plan §5.6/§7).
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import models as m
from .config import is_postgres


def _count(db: Session, model, *conds) -> int:
    stmt = select(func.count()).select_from(model)
    for c in conds:
        stmt = stmt.where(c)
    return int(db.scalar(stmt) or 0)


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
