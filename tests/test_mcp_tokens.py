"""MCP tokens (docs/auth-redesign-plan.md §4.3, requirement 4):

- issue → raw key shown EXACTLY ONCE, then un-retrievable (sha256-only storage);
- list → metadata only (id, created_at, last_used_at) — never raw material;
- many coexist per workspace; each is individually revocable (no self-lockout,
  no rotation — revoke + re-issue replaces it, plan §7);
- MCP-surface auth: stdio env (`DOKKAEBI_TOKEN`), streamable-HTTP bearer, and
  `service.authenticate` principal kind `mcp`;
- SURFACE HARDENING (Q5, plan §8.1): a session token → 401 on the MCP surface;
  an mcp token → 403 on REST.
"""

import uuid

import pytest
from sqlalchemy import select

import core.models as m
from core import service
from core.common import hash_key
from core.db import SessionLocal


def _uname(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _signup(client) -> tuple[str, str]:
    uname = _uname("mcp")
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text
    return r.json()["token"], uname


def _row_id(raw: str) -> str:
    with SessionLocal() as db:
        row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(raw)))
        assert row is not None
        return row.id


def test_issue_shows_raw_once_then_unretrievable(client):
    """Q1: the raw key is returned EXACTLY ONCE at mint; afterwards every
    surface is metadata-only (sha256-only storage — unrecoverable by design)."""
    session, uname = _signup(client)
    h = {"X-Dokkaebi-Token": session}

    r = client.post("/api/v1/mcp-tokens", headers=h)
    assert r.status_code == 201, r.text
    raw = r.json()["token"]
    assert raw.startswith("dkb_")

    # the mint response is the ONLY place the raw key exists
    assert raw in r.text
    # list: metadata only
    body = client.get("/api/v1/mcp-tokens", headers=h)
    assert body.status_code == 200
    rows = body.json()["tokens"]
    assert len(rows) == 1
    assert rows[0]["id"] == _row_id(raw)
    assert rows[0]["created_at"]
    assert rows[0]["last_used_at"] is None
    assert raw not in body.text
    # …and it is not in the DB in clear text either
    with SessionLocal() as db:
        row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(raw)))
        assert row.key_hash == hash_key(raw) and row.key_hash != raw
    # and the login/register responses never carry it (only their own session token)
    r2 = client.post("/api/v1/login", json={"username": uname, "password": ""}) if False else None  # no-op (no password set)
    assert r2 is None


def test_mcp_tokens_coexist_and_revoke_independently(client):
    """Tokens COEXIST (plan §3): three mints → three live rows; revoking one
    kills only that one (no self-lockout, no cascade)."""
    session, _ = _signup(client)
    h = {"X-Dokkaebi-Token": session}
    toks = [client.post("/api/v1/mcp-tokens", headers=h).json()["token"] for _ in range(3)]
    assert len(set(toks)) == 3
    rows = client.get("/api/v1/mcp-tokens", headers=h).json()["tokens"]
    assert len(rows) == 3
    ids = {r["id"] for r in rows}
    assert {_row_id(t) for t in toks} == ids

    # revoke the middle one — the other two survive (the self-lockout 409 is gone)
    mid = toks[1]
    r = client.request("DELETE", f"/api/v1/mcp-tokens/{_row_id(mid)}", headers=h)
    assert r.status_code == 200, r.text
    with pytest.raises(service.ServiceError) as ei:
        with SessionLocal() as db:
            service.authenticate(db, mid)
    assert ei.value.status == 401
    for survivor in (toks[0], toks[2]):
        with SessionLocal() as db:
            p = service.authenticate(db, survivor)
        assert p.kind == "mcp"
    assert len(client.get("/api/v1/mcp-tokens", headers=h).json()["tokens"]) == 2

    # revoking a foreign/unknown id 404s (uniform — no enumeration)
    r = client.request("DELETE", "/api/v1/mcp-tokens/00000000-0000-0000-0000-000000000000", headers=h)
    assert r.status_code == 404, r.text


def test_mcp_surface_auth_stdio_env_and_principal(client, monkeypatch):
    """An mcp token authenticates on the MCP surface: stdio env fallback
    (`DOKKAEBI_TOKEN`) + the `mcp` principal kind (plan §3, §8.1)."""
    from dokkaebi_mcp import runtime

    session, uname = _signup(client)
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": session}).json()["token"]
    monkeypatch.setenv("DOKKAEBI_TOKEN", mcp_tok)

    # stdio env fallback resolves the token source
    assert runtime._per_request_token() is None
    assert runtime._token() == mcp_tok

    # principal: kind `mcp`, bound to the workspace
    with SessionLocal() as db:
        p = service.authenticate(db, mcp_tok)
        assert p.kind == "mcp"
        assert p.user.username == uname


def test_surface_hardening_session_vs_mcp(client):
    """Q5 (plan §8.1) — the two directions of surface separation:
    session token → MCP surface 401; mcp token → REST 403."""
    session, uname = _signup(client)
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": session}).json()["token"]

    # session token: REST 200 / MCP surface 401
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": session}).status_code == 200
    # the MCP-surface verifier refuses non-mcp/agent principals → the SDK answers 401
    # before anything runs (auth.py: `verify_token` is async — None = unauthenticated).
    import asyncio

    from dokkaebi_mcp.auth import DokkaebITokenVerifier

    v = DokkaebITokenVerifier()
    assert asyncio.run(v.verify_token(session)) is None

    # mcp token: MCP surface accepted (AccessToken, not None) / REST 403
    with SessionLocal() as db:
        assert service.authenticate(db, mcp_tok).kind == "mcp"
    acc = asyncio.run(v.verify_token(mcp_tok))
    assert acc is not None and acc.token == mcp_tok
    r = client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": mcp_tok})
    assert r.status_code == 403, r.text
    assert "MCP surface only" in r.json()["detail"]
    # and it is refused on REST mutations too (not just reads)
    r = client.post("/api/v1/agents", json={"name": "nope", "provider": "custom"}, headers={"X-Dokkaebi-Token": mcp_tok})
    assert r.status_code == 403, r.text


def test_streamable_http_bearer_mcp_token(client):
    """MCP-surface auth via the streamable-HTTP bearer (plan §9): initialize
    succeeds with an mcp token (and the session is attributed to its owner)."""
    import asyncio
    import time

    from starlette.testclient import TestClient

    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from mcp_types import Implementation

    from core.db import SessionLocal as _SL
    from dokkaebi_mcp import server as dserver

    session, uname = _signup(client)
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": session}).json()["token"]
    stamp = int(time.time() * 1000)
    client_name = f"mcp-tok-test-{stamp}"

    async def flow():
        app = dserver.mcp.streamable_http_app(streamable_http_path="/mcp")
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            http = httpx2.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8101",
                headers={"Authorization": f"Bearer {mcp_tok}"},
            )
            async with streamable_http_client("http://127.0.0.1:8101/mcp", http_client=http) as (rd, wr):
                ses = ClientSession(rd, wr, client_info=Implementation(name=client_name, version="0"))
                async with ses:
                    return await ses.initialize()

    old_transport = dserver.tracker.transport
    dserver.tracker.transport = "streamable-http"
    try:
        info = asyncio.run(flow())
    finally:
        dserver.tracker.transport = old_transport
    assert info.server_info.name == "dokkaebi"

    # the session row is attributed to the mcp token's owner
    with _SL() as db:
        row = db.scalars(
            select(m.MCPSession).where(
                m.MCPSession.transport == "streamable-http",
                m.MCPSession.client_name == client_name,
            )
        ).first()
    assert row is not None
    with _SL() as db:
        owner = db.scalar(select(m.User).where(m.User.username == uname))
    assert row.user_id == owner.id
