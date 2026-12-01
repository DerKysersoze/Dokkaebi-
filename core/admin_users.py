"""Admin cross-workspace user administration (docs/mockups/admin-users/README.md).

The Admin console's **Users** section (admin tier, `users.is_admin`):

1. **Password reset** — `create_reset_otp` (core/password_reset.py): a one-time
   code the user redeems on the login screen to set a new password.
2. **View-as** — `issue_view_as_token`: a 2 h token bound to the TARGET
   workspace (`Token.subject_type='view_as'`, `subject_id` = the minting
   admin, for audit). `core/auth_users.authenticate` resolves it to the
   target's principal; `server/deps.py user_dep` refuses every non-GET request
   with it (403 "read-only") — with ONE whitelisted carve-out: the on-behalf
   token revocation below (`revoke_token_on_behalf`), which requires a reason
   and writes the `token_revocations` audit row.
3. **Settings / credentials** — no new service code: the self-scoped
   functions already take a user row (`core.settings.user_settings_view`,
   `core.credentials.list_agent_credentials`, `core.credentials
   .revoke_agent_credential`); the admin router passes the TARGET's row after
   gating on `users.is_admin` here. Secrets stay hashed — no view in this
   stack ever returns a credential secret.

4. **On-behalf token revocation** (2026-11-29, docs/auth-redesign-plan.md
   §4.4) — `revoke_token_on_behalf`: an admin (directly, or THROUGH the
   view-as session — the deps.py carve-out) revokes the target's session/mcp
   token with a REQUIRED reason; the durable record is a `token_revocations`
   audit row (who/what/when/why + via_view_as). Raw token values are never
   returned — metadata only.

`list_users` is the directory all three act on (there was no admin user
directory before — `GET /api/v1/users/me` was the only user endpoint).
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth_users
from . import models as m
from .common import ServiceError, _now, hash_key


def _require_admin(admin) -> None:
    if not bool(getattr(admin, "is_admin", False)):
        raise ServiceError(403, "admin role required (users.is_admin)")


def list_users(db: Session, admin) -> list[dict]:
    """The user directory (newest-created first). Metadata only — never any
    password/credential material. 403 for non-admins (the router also gates)."""
    _require_admin(admin)
    rows = db.scalars(select(m.User).order_by(m.User.created_at.desc())).all()
    out = []
    for u in rows:
        created = auth_users._aware(u.created_at) if u.created_at else None
        out.append(
            {
                "id": u.id,
                "username": u.username,
                "is_admin": bool(u.is_admin),
                "has_password": bool(u.password_hash),
                "must_change_password": bool(u.must_change_password),
                "created_at": created.isoformat() if created else None,
            }
        )
    return out


def _view_as_ttl_hours() -> int:
    from .config import settings

    try:
        return max(1, int(settings.view_as_ttl_hours))
    except Exception:
        return 2


def issue_view_as_token(db: Session, admin, target_user_id: str) -> tuple[str, str]:
    """Mint a READ-ONLY view-as token bound to the target workspace (2 h).

    Returns (raw_token, expires_at_iso). The raw token is returned EXACTLY
    ONCE — only its sha256 is stored (token convention). The subject stamp
    follows the exact pattern of `mint_agent_token`: issue → flush → UPDATE
    subject columns (`subject_id` = the minting admin, for audit).

    404 unknown target · 403 non-admin."""
    _require_admin(admin)
    target = db.get(m.User, target_user_id)
    if target is None:
        raise ServiceError(404, "user not found")
    if target.id == admin.id:
        raise ServiceError(400, "you are already that user — just use your own session")

    expires_at = _now() + timedelta(hours=_view_as_ttl_hours())
    key = auth_users._issue_token(db, target, expires_at=expires_at)
    db.flush()
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(key)))
    if tok is not None:
        tok.subject_type = "view_as"
        tok.subject_id = admin.id  # who minted it (audit)
    return key, expires_at.isoformat()


# ---------------------------------------------------------------- on-behalf token revocation
# docs/auth-redesign-plan.md §4.4: admins cannot VIEW anyone's tokens (raw
# values are sha256-only, never returned), but they CAN revoke one on the
# user's behalf — from a view-as session (the single deps.py carve-out) or
# directly — with a REQUIRED reason, audit-logged on token_revocations.


def revoke_token_on_behalf(db: Session, actor, target_user_id: str, token_id: str, reason: str) -> dict:
    """Revoke a target user's session/mcp token on their behalf (security
    remedy, docs/auth-redesign-plan.md §4.4).

    Authority (one of):
    - direct admin: `actor.is_admin` (the normal admin session);
    - view-as session: `actor.is_view_as` with `viewed_by` set — the single
      carve-out in server/deps.py. There the target MUST be the workspace
      being viewed (`actor.id`) — uniform 404 otherwise.

    `reason` is REQUIRED (the audit contract) — 400 when missing/blank.
    The token row is hard-deleted (credentials die by deletion everywhere);
    the durable record is the `token_revocations` audit row written in the
    SAME transaction: who (revoked_by = the minting admin), which token
    (token_id + username snapshot), why (reason), via_view_as.

    404 unknown target/token (uniform — no enumeration) · 400 for agent
    tokens (wrong surface — core/credentials.py) and view_as rows (they end
    on their own TTL) · 403 non-admin."""
    reason = (reason or "").strip()
    if len(reason) < 1:
        raise ServiceError(400, "a reason is required for an on-behalf revocation (it is audit-logged)")

    if bool(getattr(actor, "is_view_as", False)):
        minting_admin_id = getattr(actor, "viewed_by", None)
        if not minting_admin_id:
            raise ServiceError(403, "view-as session has no minting admin on record — cannot revoke")
        if target_user_id != getattr(actor, "id", None):
            raise ServiceError(404, "user not found")  # uniform: can't target other workspaces from view-as
        via_view_as = True
    else:
        if not bool(getattr(actor, "is_admin", False)):
            raise ServiceError(403, "admin role required (users.is_admin)")
        minting_admin_id = actor.id
        via_view_as = False

    target = db.get(m.User, target_user_id)
    if target is None:
        raise ServiceError(404, "user not found")
    tok = db.get(m.Token, token_id)
    if tok is None or tok.user_id != target.id:
        raise ServiceError(404, "token not found")  # uniform: foreign/unknown token
    st = tok.subject_type or "user"
    if st == "agent":
        raise ServiceError(400, "agent tokens are revoked via the agent credential (core/credentials.py)")
    if st == "view_as":
        raise ServiceError(400, "view-as sessions end on their own (2 h TTL)")

    db.delete(tok)
    db.add(
        m.TokenRevocation(
            token_id=tok.id,
            user_id=target.id,
            username_snapshot=target.username,
            token_type=st,
            revoked_by=minting_admin_id,
            reason=reason,
            via_view_as=via_view_as,
        )
    )
    return {
        "revoked": True,
        "token_id": tok.id,
        "reason": reason,
        "via_view_as": via_view_as,
        "revoked_by": minting_admin_id,
    }


def list_token_revocations(db: Session, admin, target_user_id: str) -> list[dict]:
    """The target workspace's revocation audit trail (newest first, ≤100).
    Metadata only — never any token material.

    Who may read it (docs/auth-redesign-plan.md §4.4 — "also surfaced to the
    affected user in their MCP panel"): an admin (any target), the workspace
    OWNER (their own audit), or a view-as session of THIS workspace (the
    on-behalf revoker reads back the audit entry). 404 unknown target · 403
    anyone else (the router enforces the same rule)."""
    target = db.get(m.User, target_user_id)
    if target is None:
        raise ServiceError(404, "user not found")
    if not (
        bool(getattr(admin, "is_admin", False))
        or getattr(admin, "id", None) == target.id  # owner OR view-as of this workspace
    ):
        raise ServiceError(403, "admin role required (users.is_admin)")
    rows = db.scalars(
        select(m.TokenRevocation)
        .where(m.TokenRevocation.user_id == target.id)
        .order_by(m.TokenRevocation.revoked_at.desc(), m.TokenRevocation.id.desc())
        .limit(100)
    ).all()
    out = []
    for r in rows:
        by = db.get(m.User, r.revoked_by)
        out.append(
            {
                "id": r.id,
                "token_id": r.token_id,
                "username": r.username_snapshot,
                "token_type": r.token_type,
                "revoked_by": r.revoked_by,
                "revoked_by_username": by.username if by is not None else None,
                "reason": r.reason,
                "via_view_as": bool(r.via_view_as),
                "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None,
            }
        )
    return out
