"""Admin cross-workspace user administration (docs/mockups/admin-users/README.md).

The Admin console's **Users** section (admin tier, `users.is_admin`):

1. **Password reset** — `create_reset_otp` (core/password_reset.py): a one-time
   code the user redeems on the login screen to set a new password.
2. **View-as** — `issue_view_as_token`: a short-lived token bound to the
   TARGET workspace (`Token.subject_type='view_as'`, `subject_id` = the minting
   admin, for audit). `core/auth_users.authenticate` resolves it to the
   target's principal; `server/deps.py user_dep` refuses every non-GET request
   with it (403 "read-only"). The row's `user_id` is the TARGET's, so the
   target's own token purge (next fresh login, rotation, kill-on-reset) also
   retires any live view-as sessions — and `_live_user_token` filters
   `subject_type IN ('user', NULL)`, so a view-as token can never satisfy or
   break the one-live-token rule.
3. **Settings / credentials** — no new service code: the self-scoped
   functions already take a user row (`core.settings.user_settings_view`,
   `core.credentials.list_agent_credentials`, `core.credentials
   .revoke_agent_credential`); the admin router passes the TARGET's row after
   gating on `users.is_admin` here. Secrets stay hashed — no view in this
   stack ever returns a credential secret.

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
    """Mint a READ-ONLY view-as token bound to the target workspace.

    Returns (raw_token, expires_at_iso). The raw token is returned EXACTLY
    ONCE — only its sha256 is stored (token convention). `legacy_column=False`
    is essential: the legacy `users.key_hash` column must keep the target's
    own user-token hash (same discipline as agent mints in
    core/credentials.mint_agent_token). The subject stamp follows the exact
    pattern of `mint_agent_token`: issue → flush → UPDATE subject columns.

    404 unknown target · 403 non-admin."""
    _require_admin(admin)
    target = db.get(m.User, target_user_id)
    if target is None:
        raise ServiceError(404, "user not found")
    if target.id == admin.id:
        raise ServiceError(400, "you are already that user — just use your own session")

    expires_at = _now() + timedelta(hours=_view_as_ttl_hours())
    key = auth_users._issue_token(db, target, expires_at=expires_at, legacy_column=False)
    db.flush()
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(key)))
    if tok is not None:
        tok.subject_type = "view_as"
        tok.subject_id = admin.id  # who minted it (audit)
    return key, expires_at.isoformat()
