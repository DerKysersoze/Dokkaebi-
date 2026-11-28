"""MCP session routes — connection log and per-connection call history."""
from fastapi import APIRouter, Depends, Query

from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


@router.get("/api/v1/sessions")
def list_sessions(limit: int = 25, user: AuthUser = Depends(user_dep)) -> dict:
    """Automatic MCP connection records — one per client connection, logged by
    the server whether or not the agent followed the job-logging contract.
    Hidden (suppressed) sessions are excluded; see /api/v1/admin/sessions for the full log."""
    with SessionLocal() as db:
        return {"sessions": service.list_mcp_sessions(db, user, limit=limit)}

@router.get("/api/v1/sessions/{session_id}/calls")
def session_calls(
    session_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    user: AuthUser = Depends(user_dep),
) -> dict:
    """P1 call log for one connection (docs/session-capture.md): every observed MCP
    message — method, tool, args digest, error flag, duration. Owner or admin."""

    def run(db):
        service.get_mcp_session_owned(db, user, session_id, is_admin=bool(user.is_admin))
        return {"calls": service.list_mcp_session_events(db, session_id, limit=limit)}

    return _with_session(run)
