"""Token lifecycle (2026-11-29 model — docs/auth-redesign-plan.md):

- SESSION tokens (`user`) and MCP tokens (`mcp`) are NON-EXPIRING
  (`expires_at NULL`); many coexist per workspace; each is individually
  revocable. The one-live-token rule, the login 409, the rotate-on-issue,
  and the self-lockout guard are all GONE (plan §3/§7 — confirmed obsolete).
- The reaper deletes only rows past a real `expires_at` — in practice the
  AGENT (Option B) and view_as rows; session/mcp rows are immortal by shape.
- The old admin settings `token_ttl_seconds` + `tokens_never_expire` are
  REMOVED (plan §5.6) — writes 400 as unknown keys.
- Option B (docs/MCP_guardrails-plan.md Part 6): long-lived agent credential
  → short-lived agent token via `POST /api/v1/oauth/token`; agent tokens are
  valid on the MCP surface only (REST 403s), scoped to the agent's owning
  user. UNCHANGED in this redesign (plan §7.2 — Q3: keep).
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from core import service
from core import models as m
from core.common import hash_key
from core.db import SessionLocal


def _uname(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _login(client, username) -> str:
    r = client.post("/api/v1/users", json={"username": username})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def _expire_token(token_raw: str, seconds: int) -> None:
    """Backdate a token's expiry (test-only; production uses time + the reaper)."""
    with SessionLocal() as db:
        t = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(token_raw)))
        assert t is not None
        t.expires_at = datetime.now(timezone.utc) + timedelta(seconds=seconds)
        db.commit()


def _delete_token_row(token_raw: str) -> None:
    """Hard-delete a token row directly (simulates revocation/expiry for tests)."""
    with SessionLocal() as db:
        t = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(token_raw)))
        assert t is not None
        db.delete(t)
        db.commit()


# ---------------------------------------------------------------- non-expiring, coexisting tokens


def test_session_token_is_non_expiring(client):
    """Session tokens are immortal (plan §3): login mints with expires_at
    NULL; the row is subject 'user' and authenticates on REST."""
    uname = _uname("tl")
    tok = _login(client, uname)
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": tok}).status_code == 200
    with SessionLocal() as db:
        row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(tok)))
        assert row is not None
        assert row.expires_at is None  # non-expiring — no TTL machinery left
        assert (row.subject_type or "user") == "user"


def test_second_login_coexists_no_409(client):
    """The one-live-token rule is gone (plan §4.2): a second login issues a
    fresh token, 409s no one, purges nothing — both stay live."""
    uname = _uname("dup")
    first = _login(client, uname)
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text  # was 409 under the old model
    second = r.json()["token"]
    assert second != first
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": first}).status_code == 200  # old one still live
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": second}).status_code == 200


def test_mcp_tokens_stack_and_revoke_independently(client):
    """MCP tokens (plan §4.3): many coexist; each revocable on its own (no
    self-lockout, no rotation); a revoked one dies, the others survive."""
    uname = _uname("mcp")
    tok = _login(client, uname)
    h = {"X-Dokkaebi-Token": tok}
    t1 = client.post("/api/v1/mcp-tokens", headers=h).json()["token"]
    t2 = client.post("/api/v1/mcp-tokens", headers=h).json()["token"]
    assert t1 != t2

    # both listed (metadata only — never raw material)
    rows = client.get("/api/v1/mcp-tokens", headers=h).json()["tokens"]
    assert len(rows) == 2
    assert all("token" not in r and "key" not in r for r in rows)

    # both MCP-surface principals, REST-refused (Q5 hardening, plan §8.1)
    with SessionLocal() as db:
        for t in (t1, t2):
            p = service.authenticate(db, t)
            assert p.kind == "mcp"
            assert p.user.username == uname
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": t1}).status_code == 403
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": t2}).status_code == 403

    # revoke one — the other is untouched (no self-lockout, no cascade)
    with SessionLocal() as db:
        tok1_row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(t1)))
    assert client.request("DELETE", f"/api/v1/mcp-tokens/{tok1_row.id}", headers=h).status_code == 200
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": t2}).status_code == 403  # still alive (REST 403 by design)
    with pytest.raises(service.ServiceError):
        with SessionLocal() as db:
            service.authenticate(db, t1)  # the revoked one is dead
    rows = client.get("/api/v1/mcp-tokens", headers=h).json()["tokens"]
    assert len(rows) == 1


def test_reap_deletes_only_expired_rows(client):
    """The reaper (plan §5.6) now only ever touches rows with a real expiry —
    agent/view_as-shaped rows. A backdated session row (simulating a legacy
    row) dies; non-expiring session + mcp rows are immortal by shape."""
    uname = _uname("reap")
    live = _login(client, uname)
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": live}).json()["token"]

    dead = "dkb_" + secrets.token_urlsafe(24)
    with SessionLocal() as db:
        user = db.scalar(select(m.User).where(m.User.username == uname))
        # a legacy-shaped row with a real, already-passed expiry
        db.add(m.Token(user_id=user.id, key_hash=hash_key(dead), expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        db.commit()

    with SessionLocal() as db:
        n = service.reap_expired_tokens(db)
        db.commit()
    assert n >= 1

    # live + mcp rows survived; the dead row is gone
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": live}).status_code == 200
    with pytest.raises(service.ServiceError):
        with SessionLocal() as db:
            service.authenticate(db, dead)
    with SessionLocal() as db:
        assert service.authenticate(db, mcp_tok).kind == "mcp"


def test_old_token_settings_are_removed(client):
    """Plan §5.6 (Q6): `token_ttl_seconds` + `tokens_never_expire` are gone —
    writes 400 as unknown keys (session/mcp tokens are immortal; the env
    DOKKAEBI_TOKEN_TTL_SECONDS remains solely for Option B agent mints)."""
    uname = _uname("admin")
    tok = _login(client, uname)
    with SessionLocal() as db:
        u = db.scalar(select(m.User).where(m.User.username == uname))
        u.is_admin = True
        db.commit()
    h = {"X-Dokkaebi-Token": tok}
    r = client.put("/api/v1/admin/settings", json={"token_ttl_seconds": 120}, headers=h)
    assert r.status_code == 400, r.text
    assert "unknown setting" in r.json()["detail"]
    r = client.put("/api/v1/admin/settings", json={"tokens_never_expire": True}, headers=h)
    assert r.status_code == 400, r.text
    assert "unknown setting" in r.json()["detail"]
    # …and neither key appears in the settings view anymore
    keys = [row["key"] for row in client.get("/api/v1/admin/settings", headers=h).json()["settings"]]
    assert "token_ttl_seconds" not in keys
    assert "tokens_never_expire" not in keys


# ---------------------------------------------------------------- Option B: agent credentials


def _agent_id(client, h) -> str:
    r = client.post("/api/v1/agents", json={"name": f"cred-{uuid.uuid4().hex[:6]}", "provider": "custom"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_agent_credential_issue_mint_and_401_shapes(client):
    uname = _uname("agc")
    tok = _login(client, uname)
    h = {"X-Dokkaebi-Token": tok}
    agent_id = _agent_id(client, h)

    # issue (raw secret shown once)
    r = client.post(f"/api/v1/agents/{agent_id}/credentials", json={"name": "bionic"}, headers=h)
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    assert secret.startswith("dkb_sc_")

    # duplicate issue → 409 (one active credential per agent)
    r = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h)
    assert r.status_code == 409, r.text

    # mint a short-lived agent token (Marketo contract)
    r = client.post(
        "/api/v1/oauth/token",
        json={"grant_type": "client_credentials", "client_id": agent_id, "client_secret": secret},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"].startswith("dkb_")
    assert body["expires_in"] > 0
    assert "/" in body["scope"]  # "<username>/<agent_name>"
    agent_tok = body["access_token"]

    # agent token is MCP-surface only: REST refuses it
    r = client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": agent_tok})
    assert r.status_code == 403, r.text
    assert "MCP surface only" in r.json()["detail"]

    # …and on the MCP surface it resolves to the AGENT's principal (scoped to its user)
    with SessionLocal() as db:
        p = service.authenticate(db, agent_tok)
        assert p.kind == "agent"
        assert p.agent is not None and p.agent.id == agent_id
        assert p.user.username == uname

    # 401/400 shapes: wrong secret, unknown agent, bad grant — no enumeration (same 401 body)
    r = client.post("/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": agent_id, "client_secret": "dkb_sc_wrong"})
    assert r.status_code == 401 and r.json() == {"error": "invalid_client"}
    r = client.post("/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": str(uuid.uuid4()), "client_secret": secret})
    assert r.status_code == 401 and r.json() == {"error": "invalid_client"}
    r = client.post("/api/v1/oauth/token", json={"grant_type": "password", "client_id": agent_id, "client_secret": secret})
    assert r.status_code == 400 and r.json() == {"error": "unsupported_grant_type"}


def test_agent_credential_rotate_kills_old_secret(client):
    uname = _uname("agrot")
    tok = _login(client, uname)
    h = {"X-Dokkaebi-Token": tok}
    agent_id = _agent_id(client, h)

    old = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h).json()["secret"]
    new = client.post(f"/api/v1/agents/{agent_id}/credentials/rotate", json={}, headers=h).json()["secret"]
    assert new != old

    body = lambda s: client.post(
        "/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": agent_id, "client_secret": s}
    )
    assert body(old).status_code == 401  # old secret dead after rotation
    assert body(new).status_code == 200

    # revoke → minting fails; a second revoke 404s
    assert client.delete(f"/api/v1/agents/{agent_id}/credentials", headers=h).status_code == 200
    assert body(new).status_code == 401
    assert client.delete(f"/api/v1/agents/{agent_id}/credentials", headers=h).status_code == 404

    # foreign user can't touch the credential
    other = _login(client, _uname("stranger"))
    assert client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers={"X-Dokkaebi-Token": other}).status_code == 403


def test_agent_token_expires(client):
    uname = _uname("agexp")
    tok = _login(client, uname)
    h = {"X-Dokkaebi-Token": tok}
    agent_id = _agent_id(client, h)
    secret = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h).json()["secret"]
    agent_tok = client.post(
        "/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": agent_id, "client_secret": secret}
    ).json()["access_token"]
    _expire_token(agent_tok, -60)
    with pytest.raises(service.ServiceError) as ei:
        with SessionLocal() as db:
            service.authenticate(db, agent_tok)
    assert ei.value.status == 401


# ---------------------------------------------------------------- host self-healing (Option B)
# The host's agent token can die two ways: its TTL expires (reaper/auth) or
# the row is deleted. Either way the host re-mints from its long-lived
# credential on a 401 (dokkaebi_mcp/runtime.py, docs/MCP_guardrails-plan.md §6.2).
# NOTE: the owner's dashboard login NO LONGER purges tokens (plan §5.6) — that
# was the old trigger these tests simulated; expiry/deletion replaced it.


def _host_env(monkeypatch, agent_id, secret):
    """Stand up the host's credential env (Option B) with a clean mint cache."""
    from dokkaebi_mcp import runtime

    monkeypatch.setenv("DOKKAEBI_CLIENT_ID", agent_id)
    monkeypatch.setenv("DOKKAEBI_CLIENT_SECRET", secret)
    monkeypatch.delenv("DOKKAEBI_TOKEN", raising=False)
    runtime._evict_agent_mint()
    return runtime


def test_host_remints_after_agent_token_expiry(client, monkeypatch):
    """The reported bug class, end to end: the host's live agent token dies
    (TTL expiry); the host's NEXT call self-heals (re-mint + retry) instead
    of dying permanently."""
    uname = _uname("heal")
    first = _login(client, uname)
    h = {"X-Dokkaebi-Token": first}
    agent_id = _agent_id(client, h)
    secret = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h).json()["secret"]
    runtime = _host_env(monkeypatch, agent_id, secret)

    # host's first call: mints + authenticates (and caches the token)
    tok1 = runtime._token()
    with SessionLocal() as db:
        assert service.authenticate(db, tok1).kind == "agent"

    # the agent token expires (TTL) — the bug state: host's cached token is dead
    _expire_token(tok1, -60)
    with pytest.raises(service.ServiceError) as ei:
        with SessionLocal() as db:
            service.authenticate(db, tok1)
    assert ei.value.status == 401

    # …but the host's next tool call self-heals: 401 → re-mint → retry → success
    assert runtime._run(lambda db, user: user.username) == uname
    tok2 = runtime._token()
    assert tok2 != tok1  # a FRESH mint replaced the dead one in the cache
    with SessionLocal() as db:
        assert service.authenticate(db, tok2).kind == "agent"


def test_host_surfaces_actionable_error_when_credential_revoked(client, monkeypatch):
    """Token deleted AND credential revoked → the re-mint fails with a message
    the operator can act on (§6.2 failure mode), not a masked SDK error."""
    from mcp.server.mcpserver.exceptions import ToolError

    uname = _uname("healrev")
    first = _login(client, uname)
    h = {"X-Dokkaebi-Token": first}
    agent_id = _agent_id(client, h)
    secret = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h).json()["secret"]
    runtime = _host_env(monkeypatch, agent_id, secret)
    assert runtime._run(lambda db, user: "ok") == "ok"  # works while the credential is live

    # revoke the credential, then kill the host's cached token row directly
    assert client.delete(f"/api/v1/agents/{agent_id}/credentials", headers=h).status_code == 200
    _delete_token_row(runtime._token())

    with pytest.raises(ToolError) as ei:
        runtime._run(lambda db, user: "ok")
    assert "revoked or rotated" in str(ei.value)


def test_host_retry_is_bounded_when_server_keeps_rejecting(client, monkeypatch):
    """If even a FRESH mint is rejected (server keeps 401ing), the host must not
    loop: exactly one recovery re-mint, then a readable [dokkaebi 401] ToolError."""
    from mcp.server.mcpserver.exceptions import ToolError

    uname = _uname("heal2")
    tok = _login(client, uname)
    h = {"X-Dokkaebi-Token": tok}
    agent_id = _agent_id(client, h)
    secret = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h).json()["secret"]
    runtime = _host_env(monkeypatch, agent_id, secret)

    mints = []
    real_mint = runtime.service.mint_agent_token

    def counting_mint(db, cid, sec, ttl_seconds=None):
        mints.append(1)
        return real_mint(db, cid, sec, ttl_seconds)

    def always_401(db, t):
        raise service.ServiceError(401, "invalid token")

    monkeypatch.setattr(runtime.service, "mint_agent_token", counting_mint)
    monkeypatch.setattr(runtime.service, "authenticate", always_401)

    with pytest.raises(ToolError) as ei:
        runtime._run(lambda db, user: "ok")
    assert "401" in str(ei.value)
    assert len(mints) == 2  # initial mint + exactly ONE recovery re-mint — no retry loop
