"""Workspace users and agents."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import models as cm
from core import schemas as s
from core import service
from core.config import settings
from core.db import SessionLocal
from core.schemas import UserCreate, UserLogin, UserRegister, ChangePassword, ResetPassword
from server.deps import AuthUser, _agent_view, user_dep, _with_session

router = APIRouter()


class UserCreated(BaseModel):
    username: str
    user_id: str
    token: str

@router.post("/api/v1/users", response_model=UserCreated, status_code=201)
def login_or_create(payload: UserCreate) -> UserCreated:
    """DEV/TEST-only open signup (default OFF — DOKKAEBI_ALLOW_OPEN_SIGNUP).
    The canonical creation path is POST /api/v1/register with an invite code."""
    if not settings.allow_open_signup:
        raise HTTPException(403, "open signup is disabled (DOKKAEBI_ALLOW_OPEN_SIGNUP=false)")
    with SessionLocal() as db:
        try:
            user, key = service.login_or_create(db, payload.username)
            db.commit()
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None
        return UserCreated(username=user.username, user_id=user.id, token=key)


# ---- invite-code auth (docs/mockups/invite-codes/README.md) ----

@router.post("/api/v1/invites", status_code=201)
def create_invite(user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier (users.is_admin): mint a one-time invite code. The raw code
    is returned EXACTLY ONCE — only its sha256 is stored."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for invite codes (users.is_admin)")

    def run(db):
        inv, code = service.create_invite(db, user)
        return {"id": inv.id, "code": code, "expires_at": inv.expires_at.isoformat()}

    return _with_session(run)


@router.get("/api/v1/invites")
def list_invites(user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier: newest-first ACTIVE code metadata. Used codes are
    DISCARDED on claim (row deleted — docs/auth-redesign-plan.md §5.3) and
    expired ones are purged on listing (self-cleaning panel). Raw codes are
    unrecoverable by design."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for invite codes (users.is_admin)")
    with SessionLocal() as db:
        try:
            return {"invites": service.list_invites(db, user)}
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None


@router.delete("/api/v1/invites/{invite_id}")
def revoke_invite(invite_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier: delete an UNUSED code (404 when unknown — used codes are
    discarded on claim, so there is no used row to find)."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for invite codes (users.is_admin)")

    def run(db):
        service.revoke_invite(db, user, invite_id)
        return {"revoked": True}

    return _with_session(run)


@router.post("/api/v1/register", status_code=201)
def register(payload: UserRegister) -> UserCreated:
    """Create a user from the combo: username + password + one-time invite
    code. The code is consumed AND DISCARDED atomically (one-time — the row
    is deleted on claim, docs/auth-redesign-plan.md §5.3) and dies at 7 days
    if unused. The password is checked against the deployment policy (400
    when it fails — before the code is burned). Returns the new workspace
    SESSION token (shown once)."""

    def run(db):
        user, key = service.register(db, payload.username, payload.password, payload.invite_code)
        return UserCreated(username=user.username, user_id=user.id, token=key)

    return _with_session(run)


@router.post("/api/v1/login")
def login(payload: UserLogin) -> dict:
    """Password login → a fresh SESSION token (non-expiring; tokens coexist —
    docs/auth-redesign-plan.md §3, no one-live-token rule). 401 uniform
    (unknown user / no password / wrong password), 403 `password change
    required` while must_change_password is set (no token issued)."""

    def run(db):
        key = service.login(db, payload.username, payload.password)
        return {"username": payload.username.strip().lower(), "token": key}

    return _with_session(run)


@router.post("/api/v1/change-password")
def change_password(payload: ChangePassword) -> dict:
    """Verify the current password and set a new one (must satisfy the
    deployment password policy — default min 8; 400 with the active
    requirement when it fails). Clears must_change_password. 404 unknown
    user · 400 legacy token-only account · 401 wrong current password."""

    def run(db):
        service.change_password(db, payload.username, payload.current_password, payload.new_password)
        return {"changed": True}

    return _with_session(run)


@router.post("/api/v1/reset-password")
def reset_password(payload: ResetPassword) -> dict:
    """Redeem an admin-minted one-time reset code (login screen: the code goes
    in the password field + new password). 404 unknown user · 401 invalid code
    (uniform) · 400 already used / expired · 400 new password fails the
    deployment policy (checked BEFORE the code is burned). When the code was
    minted with kill_live_tokens (admin's toggle, default ON — Q4), the
    user's live tokens — session AND mcp — are purged."""

    def run(db):
        service.reset_password(db, payload.username, payload.otp, payload.new_password)
        return {"changed": True}

    return _with_session(run)

@router.get("/api/v1/users/me")
def me(user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        agents = service.list_agents(db, user)
        owner = db.get(cm.User, user.id)
        must_change = bool(owner.must_change_password) if owner is not None else False
        viewing_as = None
        if getattr(user, "is_view_as", False) and user.viewed_by:
            viewer = db.get(cm.User, user.viewed_by)
            if viewer is not None:
                viewing_as = {"viewer_username": viewer.username}
        return {
            "username": user.username,
            "user_id": user.id,
            "is_admin": bool(getattr(user, "is_admin", False)),
            "must_change_password": must_change,
            "viewing_as": viewing_as,  # {viewer_username} on view-as sessions; null otherwise
            "agents": [_agent_view(a) for a in agents],
        }

@router.post("/api/v1/agents", status_code=201)
def register_agent(payload: s.AgentRegister, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        agent = service.register_agent(db, user, payload)
        return _agent_view(agent)

    return _with_session(run)

@router.get("/api/v1/agents")
def list_agents(user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return {"agents": [_agent_view(a) for a in service.list_agents(db, user)]}
