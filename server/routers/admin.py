"""Admin console routes — user-level /settings + /mcp-tokens, the public
/password-policy, and deployment-level /admin/* (incl. the on-behalf token
revocation + audit, docs/auth-redesign-plan.md §4.4)."""
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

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

# ---------------------------------------------------------------- provider API keys
# docs/models-keys-plan.md — the "Models & digests" section's key store.
# WRITE-ONLY by design: PUT accepts key material (null clears → env fallback);
# GET returns STATUS ONLY (set/source/updated_at) — key values never leave the
# server, to anyone, including admins (decision D6: not even last-4).
# Both routes are admin-gated (decision D4: members learn nothing about
# deployment credentials — not even whether one is set).

@router.get("/api/v1/admin/provider-keys")
def get_provider_keys(user: AuthUser = Depends(user_dep)) -> dict:
    """Provider-key STATUS (never values) — admin tier only."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for provider keys (users.is_admin)")
    from core import keys as pk
    return pk.status_view()

@router.put("/api/v1/admin/provider-keys")
def put_provider_keys(payload: dict = Body(...), user: AuthUser = Depends(user_dep)) -> dict:
    """Set (string) or clear (null) provider keys — admin tier only.
    Unknown providers / non-string values 400; the response is status-only."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for provider keys (users.is_admin)")
    from core import keys as pk
    if not isinstance(payload, dict):
        raise HTTPException(400, "expected a {provider: key-or-null} object")
    for name, raw in payload.items():
        name = str(name).strip().lower()
        if name not in pk.PROVIDERS:
            raise HTTPException(400, f"unknown provider '{name}' — expected one of: {', '.join(pk.PROVIDERS)}")
        try:
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                pk.clear_key(name, actor_id=user.id)
            elif isinstance(raw, str):
                pk.set_key(name, raw, actor_id=user.id)
            else:
                raise HTTPException(400, f"{name}: expected a string key or null")
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    return pk.status_view()

@router.post("/api/v1/admin/provider-keys/{provider}/test")
def test_provider_key_route(provider: str, user: AuthUser = Depends(user_dep)) -> dict:
    """The UI's Test button (decision D5): a $0 models-list ping proving the
    EFFECTIVE key (saved or env) works. No network call when no key exists."""
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required for provider keys (users.is_admin)")
    from core import keys as pk
    ok, detail = pk.test_key(provider)
    return {"ok": ok, "detail": detail}

# ---------------------------------------------------------------- MCP tokens
# MCP CLIENT credentials for this workspace (docs/auth-redesign-plan.md §4.3):
# NON-EXPIRING, many may coexist, each individually revocable. The raw key is
# returned EXACTLY ONCE at mint (sha256-only storage — never retrievable
# again; the dashboard shows it masked with click-to-reveal at mint time).
# These tokens are MCP-surface-only: server/deps.py 403s them on REST.

@router.get("/api/v1/mcp-tokens")
def list_mcp_tokens(user: AuthUser = Depends(user_dep)) -> dict:
    """This workspace's MCP tokens — METADATA ONLY (`id`, `created_at`,
    `last_used_at`); keys are stored hashed and never returned."""
    with SessionLocal() as db:
        return {"tokens": service.list_mcp_tokens(db, user)}


@router.post("/api/v1/mcp-tokens", status_code=201)
def issue_mcp_token(user: AuthUser = Depends(user_dep)) -> dict:
    """Mint a fresh MCP token (dashboard MCP panel). The raw key is shown
    ONCE — save it now; it cannot be recovered later."""

    def run(db):
        return {"token": service.issue_mcp_token(db, user)}

    return _with_session(run)


@router.delete("/api/v1/mcp-tokens/{token_id}")
def revoke_mcp_token(token_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Revoke one of this workspace's MCP tokens (no reason required — the
    owner's own credential; tokens coexist, so there is no self-lockout).
    404 unknown/foreign or non-`mcp` rows (uniform)."""

    def run(db):
        service.revoke_mcp_token(db, user, token_id)
        return {"ok": True}

    return _with_session(run)


@router.get("/api/v1/password-policy")
def get_password_policy() -> dict:
    """The effective deployment password policy (PUBLIC — the login screen
    shows the requirement as a hint pre-auth; holds no secret)."""
    with SessionLocal() as db:
        return {"policy": service.password_policy(db)}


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


# ---------------------------------------------------------------- on-behalf token revocation
# docs/auth-redesign-plan.md §4.4: admins cannot VIEW anyone's tokens (raw
# values are sha256-only, never returned), but they CAN revoke one on the
# user's behalf — from a direct admin session or from WITHIN a view-as session
# (the single server/deps.py carve-out) — with a REQUIRED reason. The credential
# row is hard-deleted; the durable record is the token_revocations audit row
# (who/which/why/via_view_as) written in the same transaction.

class RevokeTokenBody(BaseModel):
    reason: str = Field(min_length=1, description="REQUIRED — audit-logged on token_revocations")


@router.delete("/api/v1/admin/users/{user_id}/tokens/{token_id}")
def admin_revoke_user_token(
    user_id: str,
    token_id: str,
    body: RevokeTokenBody,
    user: AuthUser = Depends(user_dep),
) -> dict:
    """Revoke a session or MCP token of the target workspace ON BEHALF (security
    remedy). `reason` is REQUIRED (audit contract — 400 when missing/blank).
    From a view-as session the target must be the workspace being viewed
    (uniform 404 otherwise). Agent tokens 400 (use the agent credential);
    view_as rows 400 (they end on their own TTL)."""
    _require_admin(user)

    def run(db):
        t = _target(db, user_id)
        return service.revoke_token_on_behalf(db, user, t.id, token_id, body.reason)

    return _with_session(run)


# ---------------------------------------------------------------- skill-rules section
# The Admin console's Skill-rules area (docs/skill-serving-plan.md): the
# server-served protocol MD. READABLE by every workspace (it's the protocol
# doc — agents fetch it via the MCP surface anyway); WRITES are admin tier
# and append-only (a new revision per save — the history is the audit trail).

class SkillRuleBody(BaseModel):
    content_md: str = Field(min_length=1)


@router.get("/api/v1/admin/skill-rules")
def get_skill_rules(user: AuthUser = Depends(user_dep)) -> dict:
    """Current rules MD + provenance — DB-first, file-fallback, read per call
    (an admin edit is live on the next call, no server restart)."""
    with SessionLocal() as db:
        try:
            return service.get_skill_md(db)
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None


@router.put("/api/v1/admin/skill-rules")
def put_skill_rules(payload: SkillRuleBody, user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier: append a new rules revision. Appends never mutate — the
    history (GET /history) is the durable record of who changed the rules."""
    _require_admin(user)

    def run(db):
        return service.save_rule(db, user, payload.content_md)

    return _with_session(run)


@router.post("/api/v1/admin/skill-rules/reset")
def reset_skill_rules(user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier: re-adopt the repo seed file as a NEW revision — append-only,
    the history before the reset stays intact."""
    _require_admin(user)

    def run(db):
        return service.reset_to_seed(db, user)

    return _with_session(run)


@router.get("/api/v1/admin/skill-rules/history")
def skill_rules_history(limit: int = 20, user: AuthUser = Depends(user_dep)) -> dict:
    """Admin tier: the revision audit trail, newest first (≤100)."""
    _require_admin(user)
    with SessionLocal() as db:
        return {"history": service.list_revisions(db, limit=limit)}


@router.get("/api/v1/admin/users/{user_id}/token-revocations")
def admin_token_revocations(user_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """The target workspace's revocation audit trail (newest first, ≤100) —
    who revoked, which token type, why, via_view_as. Metadata only, never any
    token material.

    Readable by an admin (any target), the workspace OWNER (plan §4.4 —
    surfaced to the affected user in their MCP panel), or a view-as session
    of this workspace (the on-behalf revoker reads back the audit entry).
    core/admin_users.list_token_revocations enforces the same rule."""
    with SessionLocal() as db:
        try:
            t = _target(db, user_id)
            if not (bool(user.is_admin) or user.id == t.id):
                raise service.ServiceError(403, "admin role required (users.is_admin)")
            return {"username": t.username, "revocations": service.list_token_revocations(db, user, t.id)}
        except service.ServiceError as e:
            raise HTTPException(e.status, e.message) from None
