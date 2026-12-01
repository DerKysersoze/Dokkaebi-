"""MCP session tracking and lifecycle."""

from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from .common import Forbidden
from .common import NotFound
from .common import ServiceError
from .common import UNSORTED
from .common import _check_project_name
from .common import _now
from .common import resolve_folder
from .jobs import _job_for_user

def mcp_session_view(s: m.MCPSession, job_folder: str | None = None) -> dict:
    # Folder (docs/project-folders.md): own assignment → its linked job's folder → Unsorted.
    folder = (s.project or "").strip() or (job_folder or "") or UNSORTED
    return {
        "id": s.id,
        "hidden": bool(s.hidden),
        "client_name": s.client_name,
        "client_version": s.client_version,
        "protocol_version": s.protocol_version,
        "transport": s.transport,
        "started_at": s.started_at,
        "ended_at": s.ended_at,
        "last_activity_at": s.last_activity_at,
        "tool_calls": s.tool_calls,
        "errors": s.errors,
        "first_job_id": s.first_job_id,
        "orphan": s.first_job_id is None,
        "project": (s.project or "").strip() or None,
        "folder": folder,
    }

def open_mcp_session(
    db: Session,
    user_id: str | None,
    client_name: str = "",
    client_version: str = "",
    protocol_version: str = "",
    transport: str = "stdio",
) -> m.MCPSession:
    """One row per client connection. Called by the MCP middleware on initialize."""
    s = m.MCPSession(
        user_id=user_id,
        client_name=(client_name or "")[:128],
        client_version=(client_version or "")[:64],
        protocol_version=(protocol_version or "")[:32],
        transport=transport or "stdio",
    )
    db.add(s)
    db.flush()
    return s

def note_mcp_activity(db: Session, session_id: str, user_id: str | None = None, error: bool = False) -> m.MCPSession | None:
    """Count one observed tool call. Backfills the user when the session was
    opened before authentication could resolve one (e.g. HTTP transport).
    Re-opens a row the reaper closed while the host stayed connected —
    observed activity is authoritative: an alive session is not ended."""
    s = db.get(m.MCPSession, session_id)
    if s is None:
        return None
    s.tool_calls = (s.tool_calls or 0) + 1
    if error:
        s.errors = (s.errors or 0) + 1
    if user_id and s.user_id is None:
        s.user_id = user_id
    if s.ended_at is not None:
        s.ended_at = None
    s.last_activity_at = _now()
    return s

def link_session_job(db: Session, session_id: str, job_id: str, user_id: str | None = None) -> None:
    """Attach the session's first job, so the board can show which session
    produced which job (the 'via Dokkaebi MCP' line)."""
    s = db.get(m.MCPSession, session_id)
    if s is None:
        return
    if user_id and s.user_id is None:
        s.user_id = user_id
    if s.first_job_id is None:
        s.first_job_id = job_id

def close_mcp_session(db: Session, session_id: str) -> None:
    s = db.get(m.MCPSession, session_id)
    if s is not None and s.ended_at is None:
        s.ended_at = _now()

def reap_stale_mcp_sessions(db: Session, max_idle_seconds: int = 900) -> int:
    """Close long-lived (HTTP) connections that went idle. stdio sessions end
    with their process; this is the safety net for everything else."""
    cutoff = _now() - timedelta(seconds=int(max_idle_seconds))
    rows = list(
        db.scalars(
            select(m.MCPSession).where(
                m.MCPSession.ended_at.is_(None),
                m.MCPSession.last_activity_at < cutoff,
            )
        )
    )
    for s in rows:
        s.ended_at = _now()
    if rows:
        db.flush()
    return len(rows)

def list_mcp_sessions(
    db: Session,
    user: m.User,
    limit: int = 25,
    state: str | None = None,      # "all" (default) | "live" | "ended"
    client: str | None = None,     # case-insensitive substring on the client name
    include_hidden: bool = False,  # hidden sessions are suppressed by default
) -> list[dict]:
    stmt = select(m.MCPSession).where(m.MCPSession.user_id == user.id)
    if not include_hidden:
        stmt = stmt.where(m.MCPSession.hidden.is_(False))
    if state == "live":
        stmt = stmt.where(m.MCPSession.ended_at.is_(None))
    elif state == "ended":
        stmt = stmt.where(m.MCPSession.ended_at.isnot(None))
    if client:
        stmt = stmt.where(m.MCPSession.client_name.ilike(f"%{client.strip()}%"))
    rows = db.scalars(
        stmt
        .order_by(m.MCPSession.started_at.desc(), m.MCPSession.id.desc())
        .limit(min(max(int(limit), 1), 100))
    ).all()
    # Resolve linked-job folders in ONE batch (not per session).
    job_ids = {s.first_job_id for s in rows if s.first_job_id}
    job_folders: dict[str, str] = {}
    if job_ids:
        jobs = db.scalars(select(m.Job).where(m.Job.id.in_(job_ids))).all()
        for j in jobs:
            job_folders[j.id] = resolve_folder(j.project, j.repo)
    return [mcp_session_view(s, job_folders.get(s.first_job_id)) for s in rows]

def move_job(db: Session, user: m.User, job_id: str, project: str) -> m.Job:
    """Move a job between project folders (sidebar action). No event is appended —
    sorting the board is metadata, not work; it must not reshape the fingerprint.

    Swarm v2 (docs/swarm-v2.md R3, Q1 locked):
    - moving a job OUT of a mutual-swarm bucket (into a project, or clearing the
      assignment) BREAKS its shared links — enforced here so the rule holds for
      every client (MCP included), not just the swarm canvas;
    - moving INTO a bucket keeps its links (re-homing a shared job stays shared);
    - DELIVERED projects are LOCKED — no work moves into them (409)."""
    job = _job_for_user(db, job_id, user)
    name = _check_project_name(project)  # "" clears → falls back to repo/Unsorted
    if (job.project or None) == (name or None):
        return job
    if name:
        target = db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == name))
        if target is not None:
            if target.delivered:
                raise ServiceError(409, f"project {name!r} is delivered (locked) — restore it before moving work into it")
            if target.archived:
                # 2026-11-30, user rule (served protocol MD rev 2): archived boards
                # are shelved — moving work in makes it invisible from the active
                # board and the unsorted tray, so refuse like delivered.
                raise ServiceError(409, f"project {name!r} is archived — unarchive it before moving work into it, or move it into an active project (or clear the assignment for the unsorted tray)")
            if target.kind == "project":
                for l in list(db.scalars(select(m.JobLink).where(m.JobLink.job_id == job.id)).all()):
                    db.delete(l)  # move breaks links — the job is now used by ONE project
    job.project = name or None
    db.flush()
    return job

def set_mcp_session_hidden(
    db: Session, user: m.User, session_id: str, hidden: bool, *, is_admin: bool = False
) -> m.MCPSession:
    """Suppress a connection in the console/strip (the “hide” action). The record
    itself is never deleted — observability data stays auditable. Owners may hide
    their own sessions; admins may hide any workspace's."""
    if not isinstance(hidden, bool):
        raise ServiceError(400, "expected a boolean (true/false)")
    s = db.get(m.MCPSession, session_id)
    if s is None:
        raise NotFound("session")
    if s.user_id != user.id and not is_admin:
        raise Forbidden("session")
    s.hidden = bool(hidden)
    db.flush()
    return s

def record_mcp_session_event(
    db: Session,
    session_id: str,
    method: str = "",
    tool_name: str | None = None,
    args_digest: str | None = None,
    is_error: bool = False,
    duration_ms: int = 0,
) -> m.MCPSessionEvent | None:
    """Append one observed MCP message to the connection's call log (P1).

    Called by the middleware on every inbound request — success or failure.
    Observation must never raise; the caller swallows errors and keeps serving."""
    if not session_id:
        return None
    ev = m.MCPSessionEvent(
        session_id=session_id,
        method=(method or "")[:64],
        tool_name=((str(tool_name)[:128] or None) if tool_name else None),
        args_digest=args_digest,
        is_error=bool(is_error),
        duration_ms=int(duration_ms or 0),
    )
    db.add(ev)
    return ev

def mcp_session_event_view(e: m.MCPSessionEvent) -> dict:
    return {
        "id": e.id,
        "method": e.method,
        "tool_name": e.tool_name,
        "args_digest": e.args_digest,
        "is_error": bool(e.is_error),
        "duration_ms": int(e.duration_ms or 0),
        "created_at": e.created_at,
    }

def list_mcp_session_events(db: Session, session_id: str, limit: int = 200) -> list[dict]:
    """Most recent observed messages for a connection, oldest→newest."""
    rows = list(
        db.scalars(
            select(m.MCPSessionEvent)
            .where(m.MCPSessionEvent.session_id == session_id)
            .order_by(m.MCPSessionEvent.id.desc())
            .limit(min(max(int(limit), 1), 1000))
        ).all()
    )
    rows.reverse()
    return [mcp_session_event_view(e) for e in rows]

def get_mcp_session_owned(db: Session, user: m.User, session_id: str, *, is_admin: bool = False) -> m.MCPSession:
    """Fetch a connection record with the same ownership rule as hide/strip.
    Owners see their own; admins any workspace's."""
    s_ = db.get(m.MCPSession, session_id)
    if s_ is None:
        raise NotFound("session")
    if s_.user_id != user.id and not is_admin:
        raise Forbidden("session")
    return s_
