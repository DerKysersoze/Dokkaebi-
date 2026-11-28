"""User authentication and token issuance.

Token model (2026-11-28):
- ONE live user token per workspace. `login_or_create` 409s while a valid one
  exists; the admin console's issue button rotates (replaces). Raw keys are
  stored sha256-only, so the server can never hand back an old raw key — the
  client keeps its own copy (browser localStorage / host env).
- Every new user token carries `expires_at` (default 1 h, admin-tunable
  `token_ttl_seconds`) — or `expires_at NULL` when the `tokens_never_expire`
  admin setting is on (immortal until rotated/revoked). Expiry is enforced HERE
  at auth time; the worker purges expired rows (cleanup only, never security).
- Agent tokens (Option B, docs/MCP_guardrails-plan.md Part 6): short-lived rows
  with `subject_type='agent'`, minted from a long-lived agent credential
  (core/credentials.py). Valid on the MCP surface only — REST routes 403 them
  (server/deps.py).
"""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import models as m
from .common import ServiceError
from .common import _now
from .common import hash_key


def _aware(dt: datetime) -> datetime:
    """SQLite stores naive datetimes (tz stripped on bind) — treat them as UTC so
    Python-side comparisons against `_now()` (aware UTC) don't raise TypeError.
    SQL-side comparisons are unaffected: the sqlite dialect binds aware datetimes
    as their UTC wall time, matching how every row was written."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


@dataclass
class Principal:
    """Who a token stands for. `kind='agent'` tokens resolve to the AGENT's
    owning user for scoping (attribution stays per-user) while `agent`
    carries the identity REST must refuse and MCP must accept.
    `kind='view_as'` resolves to the TARGET workspace's user (the row's
    user_id) while `viewed_by` carries the minting admin — REST must serve
    the target's data read-only (server/deps.py refuses non-GET)."""

    kind: str  # "user" | "agent" | "view_as"
    user: m.User
    agent: Optional[m.Agent] = None
    token_id: Optional[str] = None
    legacy: bool = False  # matched users.key_hash only (pre-`tokens` table)
    viewed_by: Optional[str] = None  # admin user id that minted a view_as token


def authenticate(db: Session, token: Optional[str]) -> Principal:
    if not token:
        raise ServiceError(401, "missing token (X-Dokkaebi-Token or Authorization: Bearer)")
    h = hash_key(token)
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == h))
    if tok is not None:
        if tok.expires_at is not None and _aware(tok.expires_at) <= _now():
            raise ServiceError(401, "token expired — log in again (or re-mint from the agent credential)")
        if (tok.subject_type or "user") == "agent":
            agent = db.get(m.Agent, tok.subject_id) if tok.subject_id else None
            if agent is None:
                raise ServiceError(401, "invalid token")
            user = db.get(m.User, agent.user_id)
            if user is None:
                raise ServiceError(401, "invalid token")
            _touch_last_used(db, tok.id)
            return Principal(kind="agent", user=user, agent=agent, token_id=tok.id)
        if (tok.subject_type or "user") == "view_as":
            # Admin view-as (docs/mockups/admin-users/README.md): the row's
            # user_id is the TARGET workspace; subject_id is the minting
            # admin (audit). server/deps.py enforces read-only for this kind.
            user = db.get(m.User, tok.user_id)
            if user is None:
                raise ServiceError(401, "invalid token")
            _touch_last_used(db, tok.id)
            return Principal(kind="view_as", user=user, token_id=tok.id, viewed_by=tok.subject_id)
        user = db.get(m.User, tok.user_id)
        if user is None:
            raise ServiceError(401, "invalid token")
        _touch_last_used(db, tok.id)
        return Principal(kind="user", user=user, token_id=tok.id)
    # Legacy single-token rows (pre-`tokens` table) still authenticate.
    user = db.scalar(select(m.User).where(m.User.key_hash == h))
    if user is None:
        raise ServiceError(401, "invalid token")
    _touch_last_used(db, legacy=True)
    return Principal(kind="user", user=user, legacy=True)


def _touch_last_used(db: Session, token_id: str | None = None, *, legacy: bool = False) -> None:
    """Best-effort `tokens.last_used_at` (the admin console shows it). A separate
    commit so read-only routes — which never commit their session — still record
    the touch. Never breaks auth."""
    try:
        stmt = update(m.Token)
        if token_id is not None:
            stmt = stmt.where(m.Token.id == token_id)
        elif legacy:
            # legacy path: no tokens row matched; nothing to stamp precisely
            return
        else:
            return
        db.execute(stmt.values(last_used_at=_now()))
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


def _ttl(db: Session) -> int | None:
    """Effective TTL at mint time (admin setting → env default). None when the
    `tokens_never_expire` admin setting is on — the token is then minted with
    `expires_at NULL` (immortal). Never breaks minting."""
    try:
        from .settings import token_ttl

        return token_ttl(db)
    except Exception:
        from .config import settings

        return int(settings.token_ttl_seconds)


def token_expires_at(db: Session) -> datetime | None:
    """Expiry of a newly minted token — None = `tokens_never_expire` on, so the
    row carries `expires_at NULL` and lives until rotated/revoked (authenticate,
    the one-live-token check, and the reaper all already treat NULL as live/skip)."""
    t = _ttl(db)
    return None if t is None else _now() + timedelta(seconds=int(t))


def _live_user_token(db: Session, user_id: str) -> Optional[m.Token]:
    """The user's current valid workspace token (expires_at NULL = legacy long-lived)."""
    return db.scalar(
        select(m.Token)
        .where(
            m.Token.user_id == user_id,
            (m.Token.subject_type == "user") | (m.Token.subject_type.is_(None)),
            (m.Token.expires_at.is_(None)) | (m.Token.expires_at > _now()),
        )
        .order_by(m.Token.created_at.desc())
        .limit(1)
    )


def _purge_user_tokens(db: Session, user_id: str, *, keep_token_id: Optional[str] = None) -> int:
    """Delete this user's token rows (user + agent, live + expired). Also clears
    the legacy `users.key_hash` column when nothing remains — otherwise the
    legacy auth path in `authenticate` would still accept the old raw key."""
    from sqlalchemy import and_

    conds = [m.Token.user_id == user_id]
    if keep_token_id is not None:
        conds.append(m.Token.id != keep_token_id)
    n = int(db.execute(delete(m.Token).where(and_(*conds))).rowcount or 0)
    remaining = db.scalar(
        select(m.Token.id)
        .where(m.Token.user_id == user_id, (m.Token.subject_type == "user") | (m.Token.subject_type.is_(None)))
        .limit(1)
    )
    if remaining is None:
        owner = db.get(m.User, user_id)
        if owner is not None and (owner.key_hash or "") != "":
            owner.key_hash = ""
    return n


def _issue_token(db: Session, user, *, expires_at, legacy_column: bool = True) -> str:
    """Issue a fresh token for a user. `user` may be an AuthUser stub (routes) —
    the legacy key_hash column update must land on the real row, not the
    request-scoped object.

    `legacy_column=False` (agent mints): do NOT stamp the legacy `users.key_hash`
    with an AGENT token's hash — that column is the legacy single USER token, and
    a hash left there would keep authenticating via the legacy fallback path
    (authenticate() checks users.key_hash when the tokens row is gone) long after
    the agent token's TTL expires."""
    key = "dkb_" + secrets.token_urlsafe(24)
    h = hash_key(key)
    if legacy_column:
        if isinstance(user, m.User):
            user.key_hash = h  # legacy column — set BEFORE any flush (users.key_hash is NOT NULL)
        else:
            owner = db.get(m.User, user.id)  # AuthUser stub from a route
            if owner is not None:
                owner.key_hash = h
    if getattr(user, "id", None) is None:
        db.flush()  # materialize user.id (Python-side default) before the Token FK reference
    db.add(m.Token(user_id=user.id, key_hash=h, expires_at=expires_at))
    return key


def create_user(db: Session, username: str) -> tuple[m.User, str]:
    username = username.strip().lower()
    if db.scalar(select(m.User.id).where(m.User.username == username)):
        raise ServiceError(409, f"username '{username}' is taken")
    user = m.User(username=username)
    db.add(user)
    return user, _issue_token(db, user, expires_at=token_expires_at(db))


def login_or_create(db: Session, username: str) -> tuple[m.User, str]:
    """Dashboard login. New user → first token (TTL-bound). Existing user with a
    VALID token → 409: one live token per workspace — use the stored raw key, or
    replace it via the admin console ("+ new token" rotates). Existing user with
    no valid token (expired/revoked) → expired rows are purged and exactly one
    fresh token is issued. So a token is issued once, lives its TTL, and is
    replaced only after it dies — not on every login."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None:
        user = m.User(username=username)
        db.add(user)
    elif _live_user_token(db, user.id) is not None:
        raise ServiceError(
            409,
            "a valid token already exists for this workspace — use your stored one, "
            "or replace it with '+ new token' in the admin console",
        )
    else:
        _purge_user_tokens(db, user.id)
    # A fresh user must NOT be flushed before this point: `users.key_hash` is
    # NOT NULL and is only filled by `_issue_token`, which sets it BEFORE its
    # own flush (the same flush that materializes `user.id`). Flushing first
    # would insert a NULL hash → IntegrityError.
    return user, _issue_token(db, user, expires_at=token_expires_at(db))


def reap_expired_tokens(db: Session) -> int:
    """Delete token rows past their `expires_at` (user + agent). Cleanup only —
    expiry is already enforced at auth time, so a reaper outage never keeps a
    dead token alive."""
    now = _now()
    res = db.execute(delete(m.Token).where(m.Token.expires_at.isnot(None), m.Token.expires_at <= now))
    return int(res.rowcount or 0)
