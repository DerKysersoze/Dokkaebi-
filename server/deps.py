"""Shared dependencies and view helpers for the API routers."""
from fastapi import Header, HTTPException, Request
from pydantic import ValidationError

from core import models as m
from core import service
from core.db import SessionLocal


class AuthUser:
    """Detached identity — safe to pass around after the auth session closes."""

    def __init__(self, id: str, username: str, is_admin: bool = False, *, is_view_as: bool = False, viewed_by: str | None = None):
        self.id = id
        self.username = username
        self.is_admin = is_admin  # admin tier (docs/mockups/admin-area/README.md)
        # View-as (docs/mockups/admin-users/README.md): identity is the TARGET
        # workspace; `is_view_as` marks the read-only session and `viewed_by`
        # is the minting admin (banner + audit).
        self.is_view_as = is_view_as
        self.viewed_by = viewed_by


def user_dep(
    request: Request,
    x_dokkaebi_token: str | None = Header(default=None, alias="X-Dokkaebi-Token"),
    authorization: str | None = Header(default=None),
) -> AuthUser:
    token = x_dokkaebi_token or ""
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(401, "missing token (X-Dokkaebi-Token header or Authorization: Bearer)")
    with SessionLocal() as db:
        try:
            p = service.authenticate(db, token)
            if p.kind == "agent":
                raise HTTPException(403, "agent tokens are valid on the MCP surface only")
            if p.kind == "view_as":
                # THE read-only guard (docs/mockups/admin-users/README.md): one
                # chokepoint — every authenticated REST route depends on this.
                # GET/HEAD/OPTIONS serve the target workspace read-only; every
                # mutation is refused before any service call runs.
                if request.method not in ("GET", "HEAD", "OPTIONS"):
                    raise HTTPException(
                        403,
                        "view-as session is read-only — exit the view-as session to make changes",
                    )
                return AuthUser(
                    p.user.id,
                    p.user.username,
                    bool(getattr(p.user, "is_admin", False)),
                    is_view_as=True,
                    viewed_by=p.viewed_by,
                )
            return AuthUser(p.user.id, p.user.username, bool(getattr(p.user, "is_admin", False)))
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None

def _with_session(fn, user=None):
    """Run a service call in its own transaction; map ServiceError → HTTP.

    When `user` is given (event-creating endpoints), connected WebSocket clients for that
    user are woken AFTER commit so they see the new events immediately — otherwise they'd
    wait out the ~5 s safety net. Read-only endpoints pass no user and never wake anyone."""
    with SessionLocal() as db:
        try:
            result = fn(db)
            db.commit()  # sessions do NOT auto-commit on context exit
            if user is not None:
                from server.routers.ws import _wake  # lazy — avoids a cycle at import time
                _wake(user.id)
            return result
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None
        except ValidationError as e:
            # Some routes validate canonical schemas (core/schemas.py) inside the handler
            # (the body model omits job_id). Surface as a readable 422, not a 500 —
            # same principle as the MCP ToolError fix (docs/MCP_guardrails-plan.md P1).
            err = (e.errors() or [{}])[0]
            loc = ".".join(str(p) for p in err.get("loc", ()))
            msg = f"{loc}: {err['msg']}" if loc else str(err.get("msg", "invalid arguments"))
            raise HTTPException(422, f"invalid arguments — {msg}") from None

def _agent_view(a: m.Agent) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "provider": a.provider,
        "model": a.model,
        "tags": a.tags or [],
        "created_at": a.created_at,
    }
