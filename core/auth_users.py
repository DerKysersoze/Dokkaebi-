"""User authentication and token issuance.

Token model (2026-11-29, docs/auth-redesign-plan.md):
- Two user-facing credential classes, both NON-EXPIRING (`expires_at NULL`):
  - `user` (session) — minted on password login / registration; the REST
    surface (server/deps.py). Many may coexist; each is individually
    revocable. There is NO one-live-token rule and NO rotation: revoke +
    re-issue replaces it (plan §7: the old TTL/rotation machinery was
    confirmed obsolete and removed).
  - `mcp` — minted from the dashboard's MCP panel (`POST /api/v1/mcp-tokens`,
    `issue_mcp_token` here); the MCP surface (dokkaebi_mcp/auth.py). Same
    non-expiring / coexisting / revocable rules.
- Surface separation (hardening, plan §8.1): `server/deps.py` refuses `mcp`
  principals on REST; `dokkaebi_mcp/auth.py` accepts only `mcp` + `agent` on
  the MCP surface. A leaked dashboard session token can no longer act as an
  MCP client, and a leaked MCP token can't drive the dashboard.
- Agent tokens (Option B, docs/MCP_guardrails-plan.md Part 6) stay
  SHORT-LIVED (`expires_at` set at mint, core/credentials.py) and MCP-only;
  view_as tokens stay 2 h and REST-only (read-only, one carve-out).
- The legacy `users.key_hash` fallback is REMOVED — pre-`tokens`-table keys
  were backfilled into the tokens table (server/main.py `_backfill_tokens`,
  migration 0013) and the column is no longer written.
- Raw keys are sha256-only (core/common.py `hash_key`): the raw value is
  returned to the client EXACTLY ONCE at mint and never stored — so it can
  never be shown again (dashboard shows it masked, click-to-reveal, at mint
  time only; plan Q1).
"""

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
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
    """Who a token stands for.

    kind:
    - "user"    — dashboard SESSION token (REST surface).
    - "mcp"     — MCP client token (MCP surface; REST 403s, server/deps.py).
    - "agent"   — Option B short-lived token; `agent` is the owning agent.
                  Resolves to the AGENT's owning user for scoping
                  (attribution stays per-user); MCP surface only.
    - "view_as" — read-only admin session: `user` is the TARGET workspace,
                  `viewed_by` is the minting admin (audit). REST serves the
                  target's data read-only; the single carve-out is the
                  on-behalf token revocation (server/deps.py whitelist +
                  core/admin_users.revoke_token_on_behalf).
    """

    kind: str  # "user" | "mcp" | "agent" | "view_as"
    user: m.User
    agent: Optional[m.Agent] = None
    token_id: Optional[str] = None
    viewed_by: Optional[str] = None  # admin user id that minted a view_as token


def authenticate(db: Session, token: Optional[str]) -> Principal:
    if not token:
        raise ServiceError(401, "missing token (X-Dokkaebi-Token or Authorization: Bearer)")
    h = hash_key(token)
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == h))
    if tok is None:
        # No legacy users.key_hash fallback (removed 2026-11-29 — see module
        # docstring); pre-`tokens`-table keys were backfilled into this table.
        raise ServiceError(401, "invalid token")
    # Session/mcp tokens are minted with expires_at NULL (non-expiring) and
    # skip this check; agent + view_as rows carry a real expiry.
    if tok.expires_at is not None and _aware(tok.expires_at) <= _now():
        raise ServiceError(401, "token expired — re-mint from the agent credential, or start a fresh view-as session")
    st = tok.subject_type or "user"
    if st == "agent":
        agent = db.get(m.Agent, tok.subject_id) if tok.subject_id else None
        if agent is None:
            raise ServiceError(401, "invalid token")
        user = db.get(m.User, agent.user_id)
        if user is None:
            raise ServiceError(401, "invalid token")
        _touch_last_used(db, tok.id)
        return Principal(kind="agent", user=user, agent=agent, token_id=tok.id)
    if st == "view_as":
        # Admin view-as (docs/mockups/admin-users/README.md): the row's
        # user_id is the TARGET workspace; subject_id is the minting
        # admin (audit). server/deps.py enforces read-only for this kind
        # (one carve-out: the on-behalf token revocation).
        user = db.get(m.User, tok.user_id)
        if user is None:
            raise ServiceError(401, "invalid token")
        _touch_last_used(db, tok.id)
        return Principal(kind="view_as", user=user, token_id=tok.id, viewed_by=tok.subject_id)
    if st == "mcp":
        user = db.get(m.User, tok.user_id)
        if user is None:
            raise ServiceError(401, "invalid token")
        _touch_last_used(db, tok.id)
        return Principal(kind="mcp", user=user, token_id=tok.id)
    user = db.get(m.User, tok.user_id)
    if user is None:
        raise ServiceError(401, "invalid token")
    _touch_last_used(db, tok.id)
    return Principal(kind="user", user=user, token_id=tok.id)


def _touch_last_used(db: Session, token_id: str) -> None:
    """Best-effort `tokens.last_used_at` (the MCP panel shows it). A separate
    commit so read-only routes — which never commit their session — still record
    the touch. Never breaks auth."""
    try:
        db.execute(update(m.Token).where(m.Token.id == token_id).values(last_used_at=_now()))
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


def _issue_token(db: Session, user, *, expires_at) -> str:
    """Issue a fresh token row for a user. `user` may be an AuthUser stub
    (routes) — only `user.id` is needed. Returns the RAW key (shown once by
    the caller; only its sha256 is stored).

    `expires_at=None` → non-expiring (session + mcp tokens, the 2026-11-29
    model); agent/view_as mints pass a real datetime."""
    key = "dkb_" + secrets.token_urlsafe(24)
    h = hash_key(key)
    if getattr(user, "id", None) is None:
        db.flush()  # materialize user.id (Python-side default) before the Token FK reference
    db.add(m.Token(user_id=user.id, key_hash=h, expires_at=expires_at))
    return key


def issue_session_token(db: Session, user) -> str:
    """A dashboard SESSION token (subject 'user') — NON-EXPIRING. Issued at
    password login / registration / open signup. Raw key returned ONCE."""
    return _issue_token(db, user, expires_at=None)


def issue_mcp_token(db: Session, user) -> str:
    """An MCP CLIENT token (subject 'mcp') — NON-EXPIRING, revocable.
    Minted from the dashboard's MCP panel (POST /api/v1/mcp-tokens).

    `_issue_token` writes a plain session-shaped row; flush, then stamp the
    subject so authenticate() resolves it as an `mcp` principal (MCP surface
    only). Same pattern as the agent stamp in core/credentials.mint_agent_token.
    Raw key returned EXACTLY ONCE — sha256-only storage."""
    key = _issue_token(db, user, expires_at=None)
    db.flush()
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(key)))
    if tok is not None:
        tok.subject_type = "mcp"
    return key


def list_mcp_tokens(db: Session, user) -> list[dict]:
    """This workspace's MCP tokens — METADATA ONLY (keys are stored hashed;
    the raw value is unrecoverable by design and never returned)."""
    rows = db.scalars(
        select(m.Token)
        .where(m.Token.user_id == user.id, m.Token.subject_type == "mcp")
        .order_by(m.Token.created_at.desc(), m.Token.id.desc())
    ).all()
    return [
        {
            "id": t.id,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
        }
        for t in rows
    ]


def revoke_mcp_token(db: Session, user, token_id: str) -> None:
    """Self-revoke one of this workspace's MCP tokens (no reason required —
    the owner's own credential; the AUDIT reason contract applies to admin
    on-behalf revocation, core/admin_users.revoke_token_on_behalf).

    No self-lockout guard (removed with the one-live-token rule): the user
    can always issue another from the MCP panel. 404 for unknown/foreign or
    non-`mcp` rows (uniform — no enumeration)."""
    tok = db.get(m.Token, token_id)
    if tok is None or tok.user_id != user.id or (tok.subject_type or "user") != "mcp":
        raise ServiceError(404, "token not found")
    db.delete(tok)


def create_user(db: Session, username: str) -> tuple[m.User, str]:
    """Create a user (open signup / bootstrap) + their first SESSION token
    (non-expiring). Raw key returned ONCE."""
    username = username.strip().lower()
    if db.scalar(select(m.User.id).where(m.User.username == username)):
        raise ServiceError(409, f"username '{username}' is taken")
    user = m.User(username=username)
    db.add(user)
    return user, issue_session_token(db, user)


def login_or_create(db: Session, username: str) -> tuple[m.User, str]:
    """DEV/TEST open signup (DOKKAEBI_ALLOW_OPEN_SIGNUP) — create if missing,
    always issue a fresh SESSION token. There is NO 409 and NO purge: tokens
    coexist (2026-11-29 model, docs/auth-redesign-plan.md §3). The canonical
    creation path remains POST /api/v1/register with an invite code."""
    username = username.strip().lower()
    user = db.scalar(select(m.User).where(m.User.username == username))
    if user is None:
        user = m.User(username=username)
        db.add(user)
    return user, issue_session_token(db, user)


def _purge_user_tokens(db: Session, user_id: str, *, keep_token_id: Optional[str] = None) -> int:
    """Delete this user's token rows (session + mcp + agent, live + expired).
    Remaining callers: the OTP password reset's `kill_live_tokens` toggle
    (core/password_reset.py) — an explicit security invalidation, no longer
    load-bearing for login (the one-live-token rule is gone).

    Note for agent-token rows: this kills the host's CURRENT token — a host
    that holds the long-lived agent credential self-heals
    (dokkaebi_mcp/runtime.py re-mints on 401; the credential is the trust
    anchor). To stop an agent entirely, revoke/rotate its credential
    (core/credentials.py)."""
    from sqlalchemy import and_

    conds = [m.Token.user_id == user_id]
    if keep_token_id is not None:
        conds.append(m.Token.id != keep_token_id)
    n = int(db.execute(delete(m.Token).where(and_(*conds))).rowcount or 0)
    return n


def reap_expired_tokens(db: Session) -> int:
    """Delete token rows past their `expires_at` — now only AGENT + view_as
    rows carry an expiry (session + mcp tokens are non-expiring, 2026-11-29).
    Cleanup only — expiry is enforced at auth time, so a reaper outage never
    keeps a dead token alive."""
    now = _now()
    res = db.execute(delete(m.Token).where(m.Token.expires_at.isnot(None), m.Token.expires_at <= now))
    return int(res.rowcount or 0)
