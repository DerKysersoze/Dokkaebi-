"""Per-request bearer auth on the streamable-HTTP MCP transport (limitation #5).

Drives a real Starlette app built from ``dokkaebi_mcp.server`` in-process over ASGI:
the 401 contract without a token, with an invalid token, per-user attribution at
`initialize`, tool calls running as the request's user, and session ownership across
principals. stdio is untouched — its env-token path stays covered by
test_stdio_env_token_fallback."""

import asyncio
import time

from sqlalchemy import select

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp_types import Implementation
from starlette.testclient import TestClient

from core import models as m
from core import service
from core.db import SessionLocal
from dokkaebi_mcp.server import _per_request_token, _token, mcp, tracker

BASE = "http://127.0.0.1:8101"  # arbitrary origin; the ASGI transport never leaves this process

INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "dokkaebi-auth-test", "version": "0"},
    },
}
RAW_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


def _app():
    return mcp.streamable_http_app(streamable_http_path="/mcp")


def _uid(token: str) -> str:
    with SessionLocal() as db:
        return service.authenticate(db, token).user.id


def _http_session(client_name: str) -> "m.MCPSession | None":
    """The session row opened by our initialize, pinned by its client name — other
    tests' streamable-http rows may share the second-granularity started_at."""
    with SessionLocal() as db:
        return db.scalars(
            select(m.MCPSession).where(
                m.MCPSession.transport == "streamable-http",
                m.MCPSession.client_name == client_name,
            )
        ).first()


def test_initialize_without_token_is_401_with_www_authenticate():
    with TestClient(_app()) as tc:
        r = tc.post("/mcp", json=INIT_BODY, headers={"Accept": RAW_HEADERS["Accept"]})
    assert r.status_code == 401
    www = r.headers.get("www-authenticate") or ""
    assert "Bearer" in www and 'error="invalid_token"' in www
    body = r.json()
    assert body["error"] == "invalid_token"


def test_initialize_with_invalid_token_is_401():
    with TestClient(_app()) as tc:
        r = tc.post(
            "/mcp",
            json=INIT_BODY,
            headers={"Accept": RAW_HEADERS["Accept"], "Authorization": "Bearer dkb_not_a_real_token"},
        )
    assert r.status_code == 401


def test_session_token_is_refused_on_the_mcp_surface(client, token):
    """Q5 hardening (plan §8.1): a dashboard SESSION token is REST-only —
    the MCP surface 401s it (a leaked dashboard session can no longer act
    as an MCP client)."""
    with TestClient(_app()) as tc:
        r = tc.post(
            "/mcp",
            json=INIT_BODY,
            headers={"Accept": RAW_HEADERS["Accept"], "Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 401, r.text


def test_authenticated_session_is_attributed_at_initialize(client, token):
    """Bearer auth with an MCP token (the MCP-surface credential, plan §3):
    attribution at `initialize` + a tool call running as the request's user."""
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": token}).json()["token"]
    uid = _uid(mcp_tok)
    stamp = int(time.time() * 1000)
    agent_name = f"http-auth-agent-{stamp}"
    client_name = f"http-auth-client-{stamp}"

    async def flow():
        app = _app()
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            http = httpx2.AsyncClient(
                transport=transport, base_url=BASE, headers={"Authorization": f"Bearer {mcp_tok}"}
            )
            async with streamable_http_client(f"{BASE}/mcp", http_client=http) as (read_stream, write_stream):
                session = ClientSession(read_stream, write_stream, client_info=Implementation(name=client_name, version="0"))
                async with session:
                    info = await session.initialize()
                    names = [t.name for t in (await session.list_tools()).tools]
                    await session.call_tool("agent_register", {"name": agent_name, "provider": "custom"})
            return info, names

    old_transport = tracker.transport
    tracker.transport = "streamable-http"  # what `python -m dokkaebi_mcp http` sets in __main__
    try:
        info, names = asyncio.run(flow())
    finally:
        tracker.transport = old_transport
    assert info.server_info.name == "dokkaebi"
    for tool in ("agent_register", "job_create", "job_log", "job_list"):
        assert tool in names

    row = _http_session(client_name)
    assert row is not None and row.transport == "streamable-http"
    # attributed at `initialize` by the per-request bearer — no backfill on first tool call
    assert row.user_id == uid

    with SessionLocal() as db:
        agent = db.scalar(select(m.Agent).where(m.Agent.name == agent_name))
    assert agent is not None and agent.user_id == uid


def test_session_owned_by_its_principal(client):
    # MCP-surface credentials (Q5): each owner mints an mcp token for the bearer
    ta = client.post("/api/v1/users", json={"username": f"owner-a-{int(time.time() * 1000)}"}).json()["token"]
    ta = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": ta}).json()["token"]
    tb = client.post("/api/v1/users", json={"username": f"owner-b-{int(time.time() * 1000)}"}).json()["token"]
    tb = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": tb}).json()["token"]

    async def flow():
        app = _app()
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(transport=transport, base_url=BASE) as c:
                ra = await c.post("/mcp", json=INIT_BODY, headers={**RAW_HEADERS, "Authorization": f"Bearer {ta}"})
                sid = ra.headers.get("mcp-session-id")
                rb = await c.post(
                    "/mcp",
                    json=INIT_BODY,
                    headers={**RAW_HEADERS, "Authorization": f"Bearer {tb}", "Mcp-Session-Id": sid},
                )
            return ra.status_code, sid, rb

    sa, sid, rb = asyncio.run(flow())
    assert sa in (200, 202) and sid
    # a different principal cannot reuse the session; the SDK hides it as "not found"
    assert rb.status_code == 404


def test_stdio_env_token_fallback(monkeypatch):
    """Outside an HTTP request there is no per-request identity: _token() falls back to
    DOKKAEBI_TOKEN from the process environment (stdio behavior unchanged).
    Missing token is a ToolError (readable by the model) — see
    docs/MCP_guardrails-plan.md Part 0 (was an opaque RuntimeError before 2026-11-25)."""
    from mcp.server.mcpserver.exceptions import ToolError

    monkeypatch.setenv("DOKKAEBI_TOKEN", "dkb_from_the_process_environment")
    assert _per_request_token() is None
    assert _token() == "dkb_from_the_process_environment"
    monkeypatch.delenv("DOKKAEBI_TOKEN")
    try:
        _token()
        raise AssertionError("expected ToolError without any token source")
    except ToolError as e:
        assert "stdio" in str(e) and "streamable-HTTP" in str(e)
