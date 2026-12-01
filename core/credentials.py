"""Agent credentials — Marketo `client_credentials` (docs/MCP_guardrails-plan.md
Part 6.1/6.2).

Model: the AGENT holds a long-lived secret (admin-issued, stored sha256-only,
rotated only when something is wrong). From it, short-lived agent tokens are
minted on demand (`expires_in` = env `DOKKAEBI_TOKEN_TTL_SECONDS`, default 1 h)
— a leaked token dies by itself; a leaked secret is fixed by one rotation.

Note (2026-11-29, docs/auth-redesign-plan.md §7.2): this is a SEPARATE
subsystem from the user session/mcp tokens (which are non-expiring). Agent
tokens keep their short TTL by design — the credential is the trust anchor,
the token a projection of it.

- `POST /api/v1/oauth/token` (server/routers/oauth.py) — HTTP hosts: launcher
  scripts mint before connecting.
- `dokkaebi_mcp/runtime.py` — stdio hosts: mints IN-PROCESS when the launcher
  env carries DOKKAEBI_CLIENT_ID + DOKKAEBI_CLIENT_SECRET, and re-mints when
  within 5 minutes of expiry (no client-side timer needed).

Security (baked in): the secret travels in a JSON body, never a URL; the 401
shape is identical for "unknown agent" and "wrong secret" (no enumeration);
agent tokens are valid on the MCP surface only (REST 403s, server/deps.py);
minting is rate-throttled in the oauth router."""

import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .auth_users import _issue_token
from .common import Forbidden
from .common import NotFound
from .common import ServiceError
from .common import _now
from .common import hash_key


def _ttl() -> int:
    """Agent-token TTL at mint time — env default only (the admin-tunable
    `token_ttl_seconds` setting was removed 2026-11-29 with the rotation
    machinery; the env now applies to AGENT tokens alone, per plan §7.2)."""
    from .config import settings

    try:
        return max(60, int(settings.token_ttl_seconds))
    except Exception:
        return 3600


def _agent_for_user(db: Session, user, agent_id: str) -> m.Agent:
    agent = db.get(m.Agent, agent_id)
    if agent is None or agent.user_id != getattr(user, "id", None):
        raise Forbidden("agent")
    return agent


def _active_credential(db: Session, agent_id: str) -> m.AgentCredential | None:
    return db.scalar(
        select(m.AgentCredential).where(
            m.AgentCredential.agent_id == agent_id,
            m.AgentCredential.revoked_at.is_(None),
        )
    )


def _mint_credential(db: Session, agent: m.Agent, name: str) -> str:
    secret = "dkb_sc_" + secrets.token_urlsafe(24)
    db.add(m.AgentCredential(agent_id=agent.id, name=(name or "")[:64], key_hash=hash_key(secret)))
    return secret


def issue_agent_credential(db: Session, user, agent_id: str, name: str = "") -> str:
    """Admin-area issuance: first credential for an agent. 409 when one is
    already active — rotate or revoke it first. Raw secret returned ONCE."""
    agent = _agent_for_user(db, user, agent_id)
    if _active_credential(db, agent_id) is not None:
        raise ServiceError(409, "this agent already has an active credential — rotate or revoke it first")
    return _mint_credential(db, agent, name)


def rotate_agent_credential(db: Session, user, agent_id: str, name: str = "") -> str:
    """Replace the active secret. The old secret dies immediately; a host that
    already minted a short-lived token keeps working until its `expires_at`."""
    agent = _agent_for_user(db, user, agent_id)
    old = _active_credential(db, agent_id)
    if old is not None:
        old.revoked_at = _now()
    return _mint_credential(db, agent, name)


def revoke_agent_credential(db: Session, user, agent_id: str) -> None:
    agent = _agent_for_user(db, user, agent_id)
    cred = _active_credential(db, agent_id)
    if cred is None:
        raise NotFound("credential")
    cred.revoked_at = _now()


def list_agent_credentials(db: Session, user) -> list[dict]:
    """Metadata view (secrets are hashed — never returned)."""
    agents = db.scalars(select(m.Agent).where(m.Agent.user_id == user.id).order_by(m.Agent.created_at)).all()
    out = []
    for a in agents:
        cred = _active_credential(db, a.id)
        out.append(
            {
                "agent_id": a.id,
                "agent_name": a.name,
                "has_credential": cred is not None,
                "credential_name": cred.name if cred else None,
                "credential_created_at": cred.created_at if cred else None,
                "credential_last_used_at": cred.last_used_at if cred else None,
            }
        )
    return out


def mint_agent_token(db: Session, agent_id: str, secret: str, ttl_seconds: int | None = None) -> dict:
    """Verify the agent's active secret (constant-time) and mint a short-lived
    agent token. One 401 shape for unknown agent AND wrong secret — no
    enumeration. Returns {token, expires_in, scope} — `scope` is the
    "<username>/<agent_name>" provenance line (Marketo `scope` equivalent)."""
    if not agent_id or not secret:
        raise ServiceError(401, "invalid_client")
    agent = db.get(m.Agent, agent_id)
    cred = _active_credential(db, agent_id) if agent is not None else None
    ok = cred is not None and hmac.compare_digest(cred.key_hash or "", hash_key(secret))
    if not ok:
        raise ServiceError(401, "invalid_client")
    user = db.get(m.User, agent.user_id)
    if user is None:
        raise ServiceError(401, "invalid_client")
    cred.last_used_at = _now()
    if ttl_seconds is None:
        ttl_seconds = _ttl()
    expires_at = _now() + timedelta(seconds=int(ttl_seconds))
    key = _issue_token(db, user, expires_at=expires_at)
    # _issue_token writes a plain session-shaped row; flush (sessions are
    # autoflush=False) then stamp the agent subject so authenticate() resolves
    # this as an agent principal (MCP-only).
    db.flush()
    tok = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(key)))
    if tok is not None:
        tok.subject_type = "agent"
        tok.subject_id = agent.id
    return {"token": key, "expires_in": int(ttl_seconds), "scope": f"{user.username}/{agent.name}"}
