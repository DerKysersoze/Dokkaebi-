"""Admin console routes — user-level /settings + /tokens and deployment-level /admin/*."""
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from core import models as cm
from core import service
from core.db import SessionLocal
from core.schemas import ResetOtpCreate
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


class HiddenBody(BaseModel):
    hidden: bool

@router.get("/api/v1/admin/sessions")
def admin_sessions(
    state: str = "all",
    client_name: str | None = Query(default=None, alias="client"),
    limit: int = 50,
    include_hidden: bool = False,
    user: AuthUser = Depends(user_dep),
) -> dict:
    """Console → Connections: the FULL session log (orphan or linked). Hidden
    sessions are suppressed unless `include_hidden=true` — the record is never deleted."""
    state = (state or "all").lower()
    if state not in ("all", "live", "ended"):
        raise HTTPException(400, "state must be all | live | ended")
    with SessionLocal() as db:
        return {
            "sessions": service.list_mcp_sessions(
                db, user, limit=limit,
                state=None if state == "all" else state,
                client=client_name,
                include_hidden=include_hidden,
            )
        }

@router.patch("/api/v1/admin/sessions/{session_id}")
def set_session_hidden(session_id: str, payload: HiddenBody, user: AuthUser = Depends(user_dep)) -> dict:
    """The “hide” action (P1): suppress a connection in the console and board
    strip. Owners may hide their own sessions; admins any workspace's."""

    def run(db):
        sess = service.set_mcp_session_hidden(db, user, session_id, payload.hidden, is_admin=bool(user.is_admin))
        return service.mcp_session_view(sess)

    return _with_session(run)

@router.get("/api/v1/admin/overview")
def admin_overview(request: Request, user: AuthUser = Depends(user_dep)) -> dict:
    """Console → Status: store backend, workspace rollups, queue depth, live feed."""
    from server.routers.ws import _ws_client_count  # lazy — avoids a cycle at import time

    with SessionLocal() as db:
        data = service.overview_rollup(db, user)
    data["api_version"] = request.app.version
    data["live_ws_clients"] = _ws_client_count()
    return data

@router.get("/api/v1/settings")
def get_my_settings(user: AuthUser = Depends(user_dep)) -> dict:
    """Your workspace's user-level settings (effective values + provenance)."""
    with SessionLocal() as db:
        from core import settings as st
        return {"settings": st.user_settings_view(db, user)}

@router.put("/api/v1/settings")
def put_my_settings(payload: dict = Body(...), user: AuthUser = Depends(user_dep)) -> dict:
    """Write your own preferences (board defaults, digest pref, strip display)."""

    def run(db):
        from core import settings as st
        return {"settings": st.set_user_settings(db, user, payload)}

    return _with_session(run)

@router.get("/api/v1/admin/settings")
def get_admin_settings(user: AuthUser = Depends(user_dep)) -> dict:
    """Deployment-level settings — values are readable by every workspace; only
    admins may write them. Each row carries its source (env default vs saved)."""
    with SessionLocal() as db:
        from core import settings as st
        return {"settings": st.admin_settings_view(db)}

@router.put("/api/v1/admin/settings")
def put_admin_settings(payload: dict = Body(...), user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier (users.is_admin): deployment-wide overrides. 403 otherwise."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for deployment settings (users.is_admin)")

    def run(db):
        from core import settings as st
        return {"settings": st.set_admin_settings(db, user, payload)}

    return _with_session(run)

@router.get("/api/v1/tokens")
def list_my_tokens(user: AuthUser = Depends(user_dep)) -> dict:
    """This workspace's PATs — metadata only (keys are stored hashed)."""
    with SessionLocal() as db:
        return {"tokens": service.list_token_views(db, user)}

@router.post("/api/v1/tokens", status_code=201)
def issue_my_token(user: AuthUser = Depends(user_dep)) -> dict:
    """Issue a fresh PAT (e.g. for an MCP client). The raw key is shown once."""

    def run(db):
        return {"token": service.create_user_token(db, user)}

    return _with_session(run)

@router.delete("/api/v1/tokens/{token_id}")
def delete_my_token(token_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Revoke a PAT. 409 when it is your last valid credential — issue first."""

    def run(db):
        service.revoke_token(db, user, token_id)
        return {"ok": True}

    return _with_session(run)


# ---------------------------------------------------------------- agent credentials
# Option B (docs/MCP_guardrails-plan.md Part 6): long-lived agent secret →
# short-lived agent tokens (POST /api/v1/oauth/token or in-process for stdio).
# Workspace-scoped: an agent's owner manages its credential (the console's
# per-agent actions call these).

class CredentialBody(BaseModel):
    name: str = ""


@router.get("/api/v1/agents/credentials")
def list_agent_credentials(user: AuthUser = Depends(user_dep)) -> dict:
    """This workspace's agents + credential metadata (secrets are hashed, never shown)."""
    with SessionLocal() as db:
        return {"credentials": service.list_agent_credentials(db, user)}


@router.post("/api/v1/agents/{agent_id}/credentials", status_code=201)
def issue_agent_credential(agent_id: str, body: CredentialBody = CredentialBody(), user: AuthUser = Depends(user_dep)) -> dict:
    """Issue the agent's first credential. 409 when one is already active — rotate first."""

    def run(db):
        return {"secret": service.issue_agent_credential(db, user, agent_id, body.name)}

    return _with_session(run)


@router.post("/api/v1/agents/{agent_id}/credentials/rotate")
def rotate_agent_credential(agent_id: str, body: CredentialBody = CredentialBody(), user: AuthUser = Depends(user_dep)) -> dict:
    """Replace the active secret. Old secret dies now; already-minted tokens live
    until their `expires_at`. The raw secret is returned exactly once."""

    def run(db):
        return {"secret": service.rotate_agent_credential(db, user, agent_id, body.name)}

    return _with_session(run)


@router.delete("/api/v1/agents/{agent_id}/credentials")
def revoke_agent_credential(agent_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Revoke the active credential (404 when none). Minted tokens live out their TTL."""

    def run(db):
        service.revoke_agent_credential(db, user, agent_id)
        return {"ok": True}

    return _with_session(run)


# ---------------------------------------------------------------- user-admin section
# The Admin console's Users section (docs/mockups/admin-users/README.md):
# one-time OTP password reset · read-only view-as · target settings/credentials
# read + credential revoke. All admin tier (users.is_admin) — 403 otherwise.

def _require_admin(user: AuthUser) -> None:
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required (users.is_admin)")


def _target(db, user_id: str) -> cm.User:
    t = db.get(cm.User, user_id)
    if t is None:
        raise HTTPException(404, "user not found")
    return t


@router.get("/api/v1/admin/users")
def admin_list_users(user: AuthUser = Depends(user_dep)) -> dict:
    """The user directory (admin tier): every workspace with metadata —
    never any password/credential material."""
    _require_admin(user)
    with SessionLocal() as db:
        return {"users": service.list_users(db, user)}


@router.post("/api/v1/admin/users/{user_id}/password-reset", status_code=201)
def admin_mint_reset_otp(user_id: str, body: ResetOtpCreate = ResetOtpCreate(), user: AuthUser = Depends(user_dep)) -> dict:
    """Mint a one-time password-reset code (shown EXACTLY ONCE). The user redeems
    it on the login screen: code in the password field + new password.
    `kill_live_tokens` toggle (stored on the code): ON → the reset purges the
    user's live tokens (old dkb_ key dies; fresh login then allowed); OFF →
    their token keeps working (a next password login 409s until it dies)."""
    _require_admin(user)

    def run(db):
        t = _target(db, user_id)
        row, raw = service.create_reset_otp(db, user, t.id, body.kill_live_tokens)
        return {
            "id": row.id,
            "username": t.username,
            "otp": raw,
            "expires_at": row.expires_at.isoformat(),
            "kill_live_tokens": bool(row.kill_live_tokens),
        }

    return _with_session(run)


@router.post("/api/v1/admin/users/{user_id}/view-as", status_code=201)
def admin_issue_view_as(user_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Mint a 2 h READ-ONLY view-as token bound to the target workspace
    (Token.subject_type='view_as'). Every non-GET with it 403s (server/deps.py).
    The raw token is returned EXACTLY ONCE — only its sha256 is stored."""
    _require_admin(user)

    def run(db):
        t = _target(db, user_id)
        key, expires = service.issue_view_as_token(db, user, t.id)
        return {"username": t.username, "token": key, "expires_at": expires}

    return _with_session(run)


@router.get("/api/v1/admin/users/{user_id}/settings")
def admin_user_settings(user_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """The target workspace's user-level settings (effective values + provenance).
    USER_KEYS hold no secrets (board/digest/strip preferences) — the MCP client
    secret is an AGENT credential and is never included in any settings view."""
    _require_admin(user)
    with SessionLocal() as db:
        from core import settings as st

        t = _target(db, user_id)
        return {"username": t.username, "settings": st.user_settings_view(db, t)}


@router.get("/api/v1/admin/users/{user_id}/credentials")
def admin_user_credentials(user_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """The target workspace's agents + credential metadata (name, created,
    last-used). The secret is stored sha256-only and NEVER returned — same
    guarantee as the self-scoped listing (core/credentials.py)."""
    _require_admin(user)
    with SessionLocal() as db:
        t = _target(db, user_id)
        return {"username": t.username, "credentials": service.list_agent_credentials(db, t)}


@router.delete("/api/v1/admin/users/{user_id}/agents/{agent_id}/credentials")
def admin_revoke_credential(user_id: str, agent_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Revoke the target's agent credential (admin tier). 404 when none is
    active, 403 when the agent belongs to a different workspace. Minted tokens
    live out their TTL."""
    _require_admin(user)

    def run(db):
        t = _target(db, user_id)
        service.revoke_agent_credential(db, t, agent_id)
        return {"ok": True}

    return _with_session(run)
