"""Token lifecycle (2026-11-28 model — docs/TODO.txt 2a):

- one LIVE token per workspace: login 409s while a valid one exists, and the
  admin issue button ROTATES instead of stacking;
- tokens carry `expires_at` (default 1 h, admin-tunable `token_ttl_seconds`),
  enforced at auth time; the worker reaper purges expired rows (cleanup only);
- never-expire option: the `tokens_never_expire` admin setting mints with
  `expires_at NULL` (immortal; user + agent alike) — NULL already counts as
  live for the one-live-token 409 and is skipped by the reaper;
- Option B (docs/MCP_guardrails-plan.md Part 6): long-lived agent credential →
  short-lived agent token via `POST /api/v1/oauth/token`; agent tokens are valid
  on the MCP surface only (REST 403s), scoped to the agent's owning user.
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


def _parse_ts(raw: str) -> datetime:
    """JSON datetimes may be naive (SQLite strips tz) or offset-aware — normalize to aware UTC."""
    dt = datetime.fromisoformat(raw)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# ---------------------------------------------------------------- one live token per user


def test_login_issues_one_ttl_bound_token(client):
    uname = _uname("tl")
    tok = _login(client, uname)
    rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": tok}).json()["tokens"]
    assert len(rows) == 1
    row = rows[0]
    assert row["subject"] == f"user:{uname}"  # workspace token, named in the console
    assert row["expires_at"] is not None  # TTL-bound, not legacy long-lived
    exp = _parse_ts(row["expires_at"])
    now = datetime.now(timezone.utc)
    assert timedelta(hours=0, minutes=50) < exp - now < timedelta(hours=1, minutes=10)  # ~1 h default


def test_second_login_409s_and_keeps_existing_token(client):
    uname = _uname("dup")
    first = _login(client, uname)
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 409, r.text
    # the existing token is untouched and still the only row
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": first}).status_code == 200
    rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": first}).json()["tokens"]
    assert len(rows) == 1


def test_login_after_expiry_purges_and_reissues(client):
    uname = _uname("exp")
    first = _login(client, uname)
    _expire_token(first, -60)  # expired
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": first}).status_code == 401
    second = _login(client, uname)  # no live token → issues exactly one fresh one
    assert second != first
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": first}).status_code == 401  # old row gone (purged)
    rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": second}).json()["tokens"]
    assert len(rows) == 1


def test_issue_button_rotates_not_stacks(client):
    uname = _uname("rot")
    first = _login(client, uname)
    h = {"X-Dokkaebi-Token": first}
    r = client.post("/api/v1/tokens", headers=h)
    assert r.status_code == 201, r.text
    second = r.json()["token"]
    assert second != first
    # the old raw key is DEAD now (rotation, not stacking)
    assert client.get("/api/v1/users/me", headers=h).status_code == 401
    h2 = {"X-Dokkaebi-Token": second}
    rows = client.get("/api/v1/tokens", headers=h2).json()["tokens"]
    assert len(rows) == 1
    assert client.get("/api/v1/users/me", headers=h2).status_code == 200


def test_reap_expired_tokens_purges_only_dead_rows(client):
    uname = _uname("reap")
    live = _login(client, uname)
    # a second row for the same user is impossible via login — mint one directly, then expire it
    dead = "dkb_" + secrets.token_urlsafe(24)
    with SessionLocal() as db:
        user = db.scalar(select(m.User).where(m.User.username == uname))
        db.add(m.Token(user_id=user.id, key_hash=hash_key(dead), expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        db.commit()
    with SessionLocal() as db:
        n = service.reap_expired_tokens(db)
        db.commit()
    assert n >= 1
    rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": live}).json()["tokens"]
    assert len(rows) == 1  # the live one survived


# ---------------------------------------------------------------- admin-tunable TTL


def test_token_ttl_is_admin_tunable(client):
    # promote a user to admin, set a 2-minute TTL, log in fresh — expiry ≈ +2 min
    uname = _uname("admin")
    tok = _login(client, uname)
    with SessionLocal() as db:
        u = db.scalar(select(m.User).where(m.User.username == uname))
        u.is_admin = True
        db.commit()
    r = client.put("/api/v1/admin/settings", json={"token_ttl_seconds": 120}, headers={"X-Dokkaebi-Token": tok})
    assert r.status_code == 200, r.text
    try:
        fresh = _login(client, _uname("ttl"))
        rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": fresh}).json()["tokens"]
        exp = _parse_ts(rows[0]["expires_at"])
        now = datetime.now(timezone.utc)
        assert timedelta(minutes=1) < exp - now < timedelta(minutes=3)
    finally:
        client.put("/api/v1/admin/settings", json={"token_ttl_seconds": 3600}, headers={"X-Dokkaebi-Token": tok})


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


def test_tokens_never_expire_option(client):
    # flip `tokens_never_expire` on (admin):
    #  - user login mints an expires_at-NULL token that still authenticates
    #  - the one-live-token 409 still applies (NULL counts as live)
    #  - the reaper leaves NULL rows alone
    #  - agent mints return expires_in null and an immortal token
    # then flip it back off → mints are TTL-bound again
    uname = _uname("neveradm")
    tok = _login(client, uname)
    with SessionLocal() as db:
        u = db.scalar(select(m.User).where(m.User.username == uname))
        u.is_admin = True
        db.commit()
    h = {"X-Dokkaebi-Token": tok}
    r = client.put("/api/v1/admin/settings", json={"tokens_never_expire": True}, headers=h)
    assert r.status_code == 200, r.text
    try:
        uname2 = _uname("never")
        fresh = _login(client, uname2)
        h2 = {"X-Dokkaebi-Token": fresh}
        rows = client.get("/api/v1/tokens", headers=h2).json()["tokens"]
        assert rows[0]["expires_at"] is None  # immortal, not TTL-bound
        assert client.get("/api/v1/users/me", headers=h2).status_code == 200  # still authenticates
        assert client.post("/api/v1/users", json={"username": uname2}).status_code == 409  # NULL counts as live

        # reaper: dead rows die, NULL rows survive
        with SessionLocal() as db:
            service.reap_expired_tokens(db)
            db.commit()
        assert client.get("/api/v1/users/me", headers=h2).status_code == 200

        # agent mint: expires_in null + immortal token, agent principal intact
        agent_id = _agent_id(client, h2)
        secret = client.post(f"/api/v1/agents/{agent_id}/credentials", json={}, headers=h2).json()["secret"]
        r = client.post("/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": agent_id, "client_secret": secret})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["expires_in"] is None
        with SessionLocal() as db:
            p = service.authenticate(db, body["access_token"])
            assert p.kind == "agent"
            assert p.user.username == uname2
    finally:
        client.put("/api/v1/admin/settings", json={"tokens_never_expire": False}, headers=h)

    # toggled back off → mints are TTL-bound again
    fresh2 = _login(client, _uname("ttlback"))
    rows = client.get("/api/v1/tokens", headers={"X-Dokkaebi-Token": fresh2}).json()["tokens"]
    assert rows[0]["expires_at"] is not None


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
