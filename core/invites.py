"""Invite-code registration + password auth (docs/mockups/invite-codes/README.md).

Flow: an admin (`users.is_admin`) mints a one-time invite code. The RAW code is
shown exactly once (at creation) and only its sha256 is stored — the same
convention as tokens (core/common.py `hash_key`). A new user registers with
**username + password + invite code**; the code is consumed atomically
(conditional UPDATE + rowcount, so two concurrent registrations can never both
win) and dies at `used_at` or `expires_at` (created + `invite_ttl_days`,
default 7) — whichever comes first.

Login verifies the password, then follows the EXISTING one-live-token rule
(core/auth_users.py): 409 while a valid token exists, purge + issue otherwise.
While `users.must_change_password` is set (the bootstrapped admin/admin
account) login 403s BEFORE any token is issued, and `change_password` clears
the flag.

Legacy token-only users (open signup / seed script, `password_hash` NULL) keep
authenticating with their tokens; password endpoints 400/401 for them.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import auth_users
from . import models as m
from .common import ServiceError, _now, hash_key

# ---- password KDF: stdlib scrypt, per-user 16-byte random salt, zero new deps ----
# Format: scrypt$N$r$p$<salt_hex>$<hash_hex>
_SCRYPT_N = 2 ** 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 64 * 2 ** 20  # 128*N*r = 32 MiB for these params; 64 MiB headroom

# Code alphabet: no I/L/O/0/1/… look-alikes — codes are typed by humans.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _scrypt_digest(password: str, salt: bytes) -> bytes:
    # hashlib.scrypt derives a fixed 64-byte key (no `maxlen` kwarg in the
    # Python API — the length is not a parameter).
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${_scrypt_digest(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check against a `scrypt$N$r$p$salt$hash` string.
    Returns False (never raises) on malformed storage or wrong password."""
    try:
        algo, n, r, p, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=max(_SCRYPT_MAXMEM, 128 * int(n) * int(r) * 2),
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except Exception:
        return False


# ---- invite codes ----

def generate_code() -> str:
    """20 uniform-random chars from `_CODE_ALPHABET` (~98 bits), dash-grouped
    for human entry. Uppercase + unambiguous alphabet; verify normalizes
    case/spaces before hashing."""
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(20))
    return f"DOK-{raw[0:5]}-{raw[5:10]}-{raw[10:15]}-{raw[15:20]}"


def normalize_code(code: str) -> str:
    return (code or "").strip().upper().replace(" ", "")


def _invite_ttl_days() -> int:
    from .config import settings

    try:
        return max(1, int(settings.invite_ttl_days))
    except Exception:
        return 7


def create_invite(db: Session, admin) -> tuple[m.InviteCode, str]:
    """Mint a one-time code for an admin. Returns (row, RAW code) — the raw
    string is returned to the caller exactly once and never stored."""
    if not bool(getattr(admin, "is_admin", False)):
        raise ServiceError(403, "admin role required (users.is_admin)")
    raw = generate_code()
    inv = m.InviteCode(
        code_hash=hash_key(normalize_code(raw)),
        created_by=admin.id,
        expires_at=_now() + timedelta(days=_invite_ttl_days()),
    )
    db.add(inv)
    db.flush()  # materialize inv.id (Python-side default) — the router returns it
    return inv, raw


def _require_admin(admin) -> None:
    if not bool(getattr(admin, "is_admin", False)):
        raise ServiceError(403, "admin role required (users.is_admin)")


def list_invites(db: Session, admin) -> list[dict]:
    """Newest-first invite rows (metadata only — raw codes are unrecoverable
    by design). `status`: used > expired > active."""
    _require_admin(admin)
    now = _now()
    rows = db.scalars(select(m.InviteCode).order_by(m.InviteCode.created_at.desc()).limit(200)).all()
    out = []
    for inv in rows:
        expires = auth_users._aware(inv.expires_at)
        if inv.used_at is not None:
            status = "used"
        elif expires <= now:
            status = "expired"
        else:
            status = "active"
        used_by = None
        if inv.used_by_user_id:
            u = db.get(m.User, inv.used_by_user_id)
            used_by = u.username if u else None
        out.append(
            {
                "id": inv.id,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
                "used_at": inv.used_at.isoformat() if inv.used_at else None,
                "used_by": used_by,
                "created_by_id": inv.created_by,
                "status": status,
            }
        )
    return out


def revoke_invite(db: Session, admin, invite_id: str) -> None:
    """Delete an UNUSED code. 409 when already used (audit trail stays),
    404 when unknown. Any admin may revoke (deployment tier)."""
    _require_admin(admin)
    inv = db.get(m.InviteCode, invite_id)
    if inv is None:
        raise ServiceError(404, "invite code not found")
    if inv.used_at is not None:
        raise ServiceError(409, "invite code already used — it cannot be revoked (audit row kept)")
    db.delete(inv)


# ---- registration / login / password change ----

def register(db: Session, username: str, password: str, code: str) -> tuple[m.User, str]:
    """Create a user from the username/password/invite-code combo.

    Order: username uniqueness (409) → code lookup (400 invalid) → used (400)
    → expired (400) → user row + token (the token INSERT is what fills the
    NOT NULL users.key_hash, and materializes user.id for the claim FK) →
    ATOMIC claim (conditional UPDATE, rowcount must be 1). A concurrent claim
    or a code that expired in the same instant rolls back user AND token and
    fails the registration."""
    username = username.strip().lower()
    if not username:
        raise ServiceError(422, "username is required")
    if db.scalar(select(m.User.id).where(m.User.username == username)):
        raise ServiceError(409, f"username '{username}' is taken")
    h = hash_key(normalize_code(code))
    inv = db.scalar(select(m.InviteCode).where(m.InviteCode.code_hash == h))
    if inv is None:
        raise ServiceError(400, "invite code is invalid")
    if inv.used_at is not None:
        raise ServiceError(400, "invite code already used — ask an admin for a fresh one")
    if auth_users._aware(inv.expires_at) <= _now():
        raise ServiceError(400, "invite code expired (7-day window closed) — ask an admin for a fresh one")

    user = m.User(username=username, password_hash=hash_password(password))
    db.add(user)
    # _issue_token MUST run before any flush of this user: users.key_hash is
    # NOT NULL and is only filled there (same ordering constraint as
    # create_user/login_or_create in core/auth_users.py). It also materializes
    # user.id for the claim FK below.
    key = auth_users._issue_token(db, user, expires_at=auth_users.token_expires_at(db))

    now = _now()
    # synchronize_session=False: the atomic claim must not trigger SQLAlchemy's
    # post-synchronize evaluation of the WHERE clause against identity-map
    # objects — the loaded `inv` row carries a NAIVE datetime (SQLite strips
    # tz) and comparing it to the aware `now` clause raises TypeError. The
    # UPDATE itself is plain SQL; we never read `inv` state after this.
    res = db.execute(
        update(m.InviteCode)
        .where(m.InviteCode.id == inv.id, m.InviteCode.used_at.is_(None), m.InviteCode.expires_at > now)
        .values(used_at=now, used_by_user_id=user.id)
        .execution_options(synchronize_session=False)
    )
    if not res.rowcount:
        # Lost the race (or the code expired this instant): undo user + token.
        db.rollback()
        raise ServiceError(400, "invite code is already used or just expired — ask an admin for a fresh one")

    return user, key


def login(db: Session, username: str, password: str) -> str:
    """Password login → token, under the one-live-token rule.

    401 uniform (user unknown, no password set, or wrong password — the
    response never says which). 403 `password change required` while
    `must_change_password` is set — BEFORE any token is issued. 409 while a
    valid token already exists (use the stored raw key, or rotate from the
    admin console) — the existing rule from core/auth_users.login_or_create."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise ServiceError(401, "invalid username or password")
    if user.must_change_password:
        raise ServiceError(403, "password change required — POST /api/v1/change-password first (no token issued)")
    if auth_users._live_user_token(db, user.id) is not None:
        raise ServiceError(
            409,
            "a valid token already exists for this workspace — use your stored one, "
            "or replace it with '+ new token' in the admin console",
        )
    auth_users._purge_user_tokens(db, user.id)
    return auth_users._issue_token(db, user, expires_at=auth_users.token_expires_at(db))


def change_password(db: Session, username: str, current_password: str, new_password: str) -> m.User:
    """Set a new password (min 8 chars enforced by the request schema).
    Clears `must_change_password`. 404 unknown user, 400 legacy token-only
    account (no password to verify), 401 wrong current password."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None:
        raise ServiceError(404, "user not found")
    if not user.password_hash:
        raise ServiceError(400, "this account has no password (legacy token-only user) — authenticate with your token")
    if not verify_password(current_password, user.password_hash):
        raise ServiceError(401, "current password is incorrect")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    return user


def bootstrap_admin(db: Session) -> None:
    """Idempotent bootstrap: guarantee a WORKING `admin`/`admin` workspace
    (is_admin, must_change_password until the first change). Three entry states:

    - no `admin` user → create one via `create_user` (which auto-issues a
      token — see purge note below);
    - `admin` exists with NO password — a legacy token-only account (e.g. made
      by open signup before invite auth existed; a passwordless account can
      NEVER password-login, so admin/admin would be dead on that deployment)
      → ADOPT it: default password + admin flag + force-change;
    - `admin` exists WITH a password → a real account, never touched.

    In the first two cases any live token is purged afterwards, because the
    one-live-token rule (409 on login while a valid token exists) would then
    lock the admin out of their first login. After the purge the account has
    no live credential: first login is a real password login."""
    user = db.scalar(select(m.User).where(m.User.username == "admin"))
    if user is not None and user.password_hash:
        return  # real account with its own password — leave it alone
    if user is None:
        user, _ = auth_users.create_user(db, "admin")
    # Materialize any pending state BEFORE the SQL purge: _purge_user_tokens
    # deletes by SQL and would not see a row still pending in this session
    # (rowcount 0 → the commit would flush the INSERT and leave a LIVE token,
    # which the one-live-token rule would then use to 409 the first login).
    db.flush()
    user.password_hash = hash_password("admin")
    user.is_admin = True
    user.must_change_password = True
    auth_users._purge_user_tokens(db, user.id)
