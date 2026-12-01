"""Invite-code registration + password auth (docs/mockups/invite-codes/README.md).

Flow: an admin (`users.is_admin`) mints a one-time invite code. The RAW code is
shown exactly once (at creation) and only its sha256 is stored — the same
convention as tokens (core/common.py `hash_key`). A new user registers with
**username + password + invite code**; the code is consumed atomically
(conditional UPDATE + rowcount, so two concurrent registrations can never both
win) and dies at `used_at` or `expires_at` (created + `invite_ttl_days`,
default 7) — whichever comes first.

Login verifies the password, then issues a fresh SESSION token
(core/auth_users.issue_session_token) — NON-EXPIRING, coexisting with any
other live tokens (the one-live-token rule and the 409 were REMOVED
2026-11-29, docs/auth-redesign-plan.md §5.6). While
`users.must_change_password` is set (the bootstrapped admin/admin account)
login 403s BEFORE any token is issued, and `change_password` clears the flag.

Password complexity is admin-settable (core/settings.password_policy —
default: min 8 chars, no class requirements, Q2) and is enforced in
`register`, `change_password`, and the OTP reset (core/password_reset.py).

USED INVITE CODES ARE DISCARDED: the atomic claim DELETEs the row (the spec:
once used, the code is expired and discarded — not retained). Expired rows
are purged when the admin lists codes (self-cleaning panel).

Legacy token-only users (open signup / seed script, `password_hash` NULL) keep
authenticating with their tokens; password endpoints 400/401 for them.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import delete as _delete, select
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


# ---------------------------------------------------------------- password policy
# Admin-settable (core/settings ADMIN_KEYS `password_policy`). Default
# (Q2 confirmed 2026-11-29): min length 8, NO character-class requirements —
# "by default just alphanumeric that's over 8 char required".

DEFAULT_PASSWORD_POLICY: dict = {
    "min_length": 8,
    "require_upper": False,
    "require_digit": False,
    "require_symbol": False,
}


def _policy(db: Session) -> dict:
    try:
        from .settings import password_policy

        return password_policy(db)
    except Exception:
        return dict(DEFAULT_PASSWORD_POLICY)


def check_password_policy(db: Session, password: str) -> None:
    """Enforce the deployment password policy at SET time (register, change,
    OTP reset). 400 with a readable message naming the active requirement.
    Existing passwords are never retroactively validated."""
    p = _policy(db)
    min_len = int(p.get("min_length", 8))
    if len(password) < min_len:
        raise ServiceError(400, f"password must be at least {min_len} characters")
    if p.get("require_upper") and not any(c.isupper() for c in password):
        raise ServiceError(400, "password must contain at least one uppercase letter")
    if p.get("require_digit") and not any(c.isdigit() for c in password):
        raise ServiceError(400, "password must contain at least one digit")
    if p.get("require_symbol") and not any(not c.isalnum() for c in password):
        raise ServiceError(400, "password must contain at least one symbol")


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
    """Usable invite codes, newest first (metadata only — raw codes are
    unrecoverable by design). SELF-CLEANING (2026-11-29, plan §5.3): expired
    rows — and any stray used rows from before the discard-on-use change —
    are DELETED here as the panel is viewed; used codes no longer exist
    (the atomic claim deletes them, `register`)."""
    _require_admin(admin)
    now = _now()
    rows = db.scalars(select(m.InviteCode).order_by(m.InviteCode.created_at.desc()).limit(500)).all()
    out = []
    for inv in rows:
        if inv.used_at is not None or auth_users._aware(inv.expires_at) <= now:
            db.delete(inv)  # discarded per spec (used) / window closed (expired)
            continue
        out.append(
            {
                "id": inv.id,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
                "created_by_id": inv.created_by,
                "status": "active",
            }
        )
    return out


def revoke_invite(db: Session, admin, invite_id: str) -> None:
    """Delete a code the admin doesn't want to hand out. 404 when unknown
    (used codes no longer exist — the claim deletes them; expired ones are
    purged by list_invites). Any admin may revoke (deployment tier)."""
    _require_admin(admin)
    inv = db.get(m.InviteCode, invite_id)
    if inv is None:
        raise ServiceError(404, "invite code not found")
    db.delete(inv)


# ---- registration / login / password change ----

def register(db: Session, username: str, password: str, code: str) -> tuple[m.User, str]:
    """Create a user from the username/password/invite-code combo.

    Order: username uniqueness (409) → code lookup (400 invalid) → used
    (400) → expired (400) → PASSWORD POLICY (400, admin-settable) → user row
    + SESSION token (non-expiring; materializes user.id for the claim) →
    ATOMIC claim-AND-DISCARD (conditional DELETE, rowcount must be 1 — the
    spec: once used, the code is expired and discarded, not retained).
    A concurrent claim or a code that expired in the same instant rolls back
    user AND token and fails the registration."""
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
        raise ServiceError(400, "invite code expired (window closed) — ask an admin for a fresh one")
    check_password_policy(db, password)

    user = m.User(username=username, password_hash=hash_password(password))
    db.add(user)
    # The SESSION token (non-expiring, 2026-11-29 model) is issued for
    # immediate use; it also materializes user.id (Python-side default) so
    # the claim below can reference it.
    key = auth_users.issue_session_token(db, user)

    now = _now()
    # synchronize_session=False: the atomic claim must not trigger SQLAlchemy's
    # post-synchronize evaluation of the WHERE clause against identity-map
    # objects — the loaded `inv` row carries a NAIVE datetime (SQLite strips
    # tz) and comparing it to the aware `now` clause raises TypeError. The
    # DELETE itself is plain SQL; we never read `inv` state after this.
    res = db.execute(
        _delete(m.InviteCode)
        .where(m.InviteCode.id == inv.id, m.InviteCode.used_at.is_(None), m.InviteCode.expires_at > now)
        .execution_options(synchronize_session=False)
    )
    if not res.rowcount:
        # Lost the race (or the code expired this instant): undo user + token.
        db.rollback()
        raise ServiceError(400, "invite code is already used or just expired — ask an admin for a fresh one")

    return user, key


def login(db: Session, username: str, password: str) -> str:
    """Password login → a fresh SESSION token (non-expiring, coexisting — the
    one-live-token rule, the 409, and the purge were REMOVED 2026-11-29,
    docs/auth-redesign-plan.md §5.6; logging in never invalidates another
    browser or an MCP client's token).

    401 uniform (user unknown, no password set, or wrong password — the
    response never says which). 403 `password change required` while
    `must_change_password` is set — BEFORE any token is issued."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise ServiceError(401, "invalid username or password")
    if user.must_change_password:
        raise ServiceError(403, "password change required — POST /api/v1/change-password first (no token issued)")
    return auth_users.issue_session_token(db, user)


def change_password(db: Session, username: str, current_password: str, new_password: str) -> m.User:
    """Set a new password. The NEW password must satisfy the deployment
    password policy (core/settings.password_policy — default min 8, admin-
    settable; enforced HERE so the error names the active rule).
    Clears `must_change_password`. 404 unknown user, 400 legacy token-only
    account (no password to verify), 401 wrong current password, 400 policy.
    Changing the password does NOT touch any token (session + mcp keep
    working — invalidation is the explicit admin/user revoke action)."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None:
        raise ServiceError(404, "user not found")
    if not user.password_hash:
        raise ServiceError(400, "this account has no password (legacy token-only user) — authenticate with your token")
    if not verify_password(current_password, user.password_hash):
        raise ServiceError(401, "current password is incorrect")
    check_password_policy(db, new_password)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    return user


def bootstrap_admin(db: Session) -> None:
    """Idempotent bootstrap: guarantee a WORKING `admin`/`admin` workspace
    (is_admin, must_change_password until the first change). Three entry states:

    - no `admin` user → create one via `create_user` (which auto-issues a
      session token — harmless: login never 409s anymore, 2026-11-29 model);
    - `admin` exists with NO password — a legacy token-only account (e.g. made
      by open signup before invite auth existed; a passwordless account can
      NEVER password-login, so admin/admin would be dead on that deployment)
      → ADOPT it: default password + admin flag + force-change;
    - `admin` exists WITH a password → a real account, never touched.

    (The old token-purge workaround existed only to dodge the one-live-token
    409 on the first login — that rule is gone, docs/auth-redesign-plan.md
    §5.6 — so no purge here anymore.)"""
    user = db.scalar(select(m.User).where(m.User.username == "admin"))
    if user is not None and user.password_hash:
        return  # real account with its own password — leave it alone
    if user is None:
        user, _ = auth_users.create_user(db, "admin")
    user.password_hash = hash_password("admin")
    user.is_admin = True
    user.must_change_password = True
