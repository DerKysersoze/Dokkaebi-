"""OTP password reset (docs/mockups/admin-users/README.md).

An admin (`users.is_admin`) mints a one-time reset code for a specific user.
The RAW code is shown exactly once — at creation — and only its sha256 is
stored, the same convention as invite codes (core/invites.py) and tokens
(core/common.py `hash_key`). The user redeems it on the login screen:
username + code (entered in the password field) + new password. The claim is
atomic (conditional UPDATE + rowcount), so a code is usable exactly once and
dies at `used_at` or `expires_at` (created + `otp_ttl_minutes`, default 30) —
whichever comes first.

The `kill_live_tokens` choice is made by the admin AT MINT TIME and stored on
the row: when true (DEFAULT — Q4 confirmed 2026-11-29), the successful reset
also purges the user's live tokens (session + mcp + agent — "compromise"
semantics). When false, the user's existing tokens keep working. Note
(2026-11-29, docs/auth-redesign-plan.md §5.6): the toggle is NO LONGER needed
for login to work — the one-live-token 409 it used to dodge is gone; it is
now a pure security invalidation, and the password change itself never
touches any token.

Legacy password-less accounts (open signup / seed, `password_hash` NULL) can
receive their FIRST password this way — the reset is the only path that sets a
password without verifying an existing one, and it does so under an
admin-minted, time-boxed, one-time code.
"""

import secrets
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import auth_users
from . import models as m
from .common import ServiceError, _now, hash_key
from .invites import check_password_policy
from .invites import hash_password

# Code alphabet: no I/L/O/0/1/… look-alikes — codes are typed by humans
# (same convention as the invite-code alphabet in core/invites.py).
_OTP_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _otp_ttl_minutes() -> int:
    from .config import settings

    try:
        return max(1, int(settings.otp_ttl_minutes))
    except Exception:
        return 30


def generate_otp() -> str:
    """8 uniform-random chars from `_OTP_ALPHABET` (~40 bits), dash-grouped
    for human entry: `RST-XXXX-XXXX`. Verify normalizes case/spaces/dashes
    before hashing."""
    raw = "".join(secrets.choice(_OTP_ALPHABET) for _ in range(8))
    return f"RST-{raw[0:4]}-{raw[4:8]}"


def normalize_otp(code: str) -> str:
    return (code or "").strip().upper().replace(" ", "").replace("-", "")


def _require_admin(admin) -> None:
    if not bool(getattr(admin, "is_admin", False)):
        raise ServiceError(403, "admin role required (users.is_admin)")


def create_reset_otp(db: Session, admin, user_id: str, kill_live_tokens: bool = True) -> tuple[m.PasswordResetOtp, str]:
    """Mint a one-time reset code for a user. Returns (row, RAW code) — the raw
    string is returned to the caller exactly once and never stored. A mint
    invalidates any earlier UNUSED code for the same user (one pending code at
    a time; the newest wins). 404 unknown user · 403 non-admin."""
    _require_admin(admin)
    user = db.get(m.User, user_id)
    if user is None:
        raise ServiceError(404, "user not found")
    now = _now()
    # One pending code per user: the new mint retires the old unused one.
    db.execute(delete(m.PasswordResetOtp).where(m.PasswordResetOtp.user_id == user.id, m.PasswordResetOtp.used_at.is_(None)))
    raw = generate_otp()
    otp = m.PasswordResetOtp(
        user_id=user.id,
        otp_hash=hash_key(normalize_otp(raw)),
        kill_live_tokens=bool(kill_live_tokens),
        created_by=admin.id,
        expires_at=now + timedelta(minutes=_otp_ttl_minutes()),
    )
    db.add(otp)
    db.flush()  # materialize otp.id (Python-side default) — the router returns it
    return otp, raw


def reset_password(db: Session, username: str, otp: str, new_password: str) -> m.User:
    """Redeem a reset code: set the user's password (scrypt) and clear
    `must_change_password`. ONE-TIME + time-boxed: the atomic claim (conditional
    UPDATE, rowcount must be 1) makes a second redemption impossible, even for
    concurrent attempts.

    404 unknown user · 401 invalid code (uniform — never says which code
    failed) · 400 already used · 400 expired. When the row's
    `kill_live_tokens` is set, the user's live tokens are purged AFTER the
    claim succeeds (the old dkb_ key dies; see module docstring for the
    one-live-token trade-off when it is NOT set)."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None:
        raise ServiceError(404, "user not found")
    h = hash_key(normalize_otp(otp))
    row = db.scalar(select(m.PasswordResetOtp).where(m.PasswordResetOtp.otp_hash == h))
    if row is None or row.user_id != user.id:
        # Uniform: no distinction between "never minted", "minted for someone
        # else", or "wrong code" — the response is identical.
        raise ServiceError(401, "invalid reset code")
    if row.used_at is not None:
        raise ServiceError(400, "reset code already used — ask an admin for a fresh one")
    if auth_users._aware(row.expires_at) <= _now():
        raise ServiceError(400, "reset code expired (window closed) — ask an admin for a fresh one")
    # The NEW password must satisfy the deployment policy (admin-settable —
    # default min 8, core/settings.password_policy). Checked BEFORE the claim
    # so a failing set never burns the one-time code.
    check_password_policy(db, new_password)

    now = _now()
    # synchronize_session=False: same rationale as the invite claim in
    # core/invites.register — the loaded row carries a NAIVE datetime
    # (SQLite strips tz); the UPDATE itself is plain SQL and we never read
    # `row` state after this point.
    res = db.execute(
        update(m.PasswordResetOtp)
        .where(m.PasswordResetOtp.id == row.id, m.PasswordResetOtp.used_at.is_(None), m.PasswordResetOtp.expires_at > now)
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if not res.rowcount:
        # Lost the race (concurrent redemption) — undo any pending state.
        db.rollback()
        raise ServiceError(400, "reset code is already used or just expired — ask an admin for a fresh one")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    if row.kill_live_tokens:
        # Purge AFTER the claim: if the password write fails, the code stays
        # spent but no token was destroyed (fail-safe order).
        auth_users._purge_user_tokens(db, user.id)
    return user
