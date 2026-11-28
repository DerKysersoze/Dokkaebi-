"""Automatic MCP session logging (Tier 1): the server records every client
connection and tool call regardless of whether the agent follows the job
contract. Covers the SessionTracker middleware, the service functions, and
the /api/v1/sessions surface."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from core import models as m
from core import service
from core.db import SessionLocal
from dokkaebi_mcp import server as mcp_server


_CONNECTION = object()  # stand-in for the SDK's per-connection object (session._connection)


class FakeSession:
    """Matches the SDK shape: a fresh ServerSession per message, but the same
    _connection across the whole client connection."""

    def __init__(self, connection):
        self._connection = connection


class FakeCtx:
    def __init__(self, method, params=None, connection=_CONNECTION):
        self.method = method
        self.params = params
        self.request_id = 1
        self.session = FakeSession(connection)


def drive(tracker, method, params=None, result=None, raise_error=False):
    """Run the middleware once with a fake downstream handler."""

    async def call_next(ctx):
        if raise_error:
            raise RuntimeError("boom")
        return result

    return asyncio.run(tracker(FakeCtx(method, params), call_next))


def _sessions():
    with SessionLocal() as db:
        return {s.id: s for s in db.scalars(select(m.MCPSession)).all()}


def test_initialize_opens_session_and_close_closes_it():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "FakeClient", "version": "9.9.9"}})
    assert len(tr._sessions) == 1
    sid = next(iter(tr._sessions.values()))
    row = _sessions()[sid]
    assert row.client_name == "FakeClient"
    assert row.client_version == "9.9.9"
    assert row.protocol_version == "2025-06-18"
    assert row.transport == "stdio"
    assert row.ended_at is None

    tr.close_all()
    assert _sessions()[sid].ended_at is not None


def test_initialize_without_client_info_still_opens():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", None)
    assert len(tr._sessions) == 1
    tr.close_all()


def test_initialize_ignored_for_already_known_connection():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "A", "version": "1"}})
    n_before = len(_sessions())
    drive(tr, "initialize", {"clientInfo": {"name": "A", "version": "1"}})  # re-handshake, same connection
    assert len(_sessions()) == n_before  # no duplicate row
    tr.close_all()


def test_tool_calls_counted_success_iserror_and_exception():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    drive(tr, "tools/call", result={"ok": True})
    drive(tr, "tools/call", result={"isError": True, "content": []})
    try:
        drive(tr, "tools/call", raise_error=True)
        raise AssertionError("expected the handler error to propagate")
    except RuntimeError:
        pass
    sid = next(iter(tr._sessions.values()))
    row = _sessions()[sid]
    assert row.tool_calls == 3
    assert row.errors == 2
    tr.close_all()


def test_non_tool_methods_are_not_counted():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    drive(tr, "resources/list")
    drive(tr, "notifications/initialized", result=None)
    sid = next(iter(tr._sessions.values()))
    assert _sessions()[sid].tool_calls == 0
    tr.close_all()


def test_observation_never_breaks_the_call_chain():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    result = drive(tr, "tools/call", result={"hello": "world"})
    assert result == {"hello": "world"}
    tr.close_all()


def test_link_session_job_first_only_and_user_backfill(client, token):
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    key = next(iter(tr._sessions))
    sid = tr.session_id_for(key)
    assert sid is not None
    with SessionLocal() as db:
        p = service.authenticate(db, token)
        uid = p.user.id
        service.link_session_job(db, sid, "job-1", user_id=uid)
        db.commit()
    with SessionLocal() as db:
        service.link_session_job(db, sid, "job-2")  # later jobs must not overwrite
        db.commit()
    row = _sessions()[sid]
    assert row.first_job_id == "job-1"
    assert row.user_id == uid
    tr.close_all()


def test_reap_closes_only_stale_sessions():
    fresh, stale = None, None
    with SessionLocal() as db:
        u = m.User(username=f"reaper{int(time.time() * 1000)}", key_hash="f" * 64)
        db.add(u)
        db.flush()
        fresh = service.open_mcp_session(db, u.id, "fresh", "1", "", "streamable-http")
        stale = service.open_mcp_session(db, u.id, "stale", "2", "", "streamable-http")
        stale.last_activity_at = datetime.now(timezone.utc) - timedelta(seconds=3600)
        db.commit()
    with SessionLocal() as db:
        n = service.reap_stale_mcp_sessions(db, max_idle_seconds=900)
        db.commit()
    assert n >= 1
    rows = _sessions()
    assert rows[stale.id].ended_at is not None
    assert rows[fresh.id].ended_at is None  # still active → untouched


def test_api_sessions_scoped_to_user(client, token):
    with SessionLocal() as db:
        u = service.authenticate(db, token).user
        other = m.User(username=f"other{int(time.time() * 1000)}", key_hash="f" * 64)
        db.add(other)
        db.flush()
        service.open_mcp_session(db, u.id, "Mine", "1", "", "stdio")
        service.open_mcp_session(db, other.id, "Theirs", "2", "", "stdio")
        db.commit()
    r = client.get("/api/v1/sessions")
    assert r.status_code == 401  # no token → no sessions
    r = client.get("/api/v1/sessions", headers={"X-Dokkaebi-Token": token})
    assert r.status_code == 200, r.text
    names = [s["client_name"] for s in r.json()["sessions"]]
    assert "Mine" in names
    assert "Theirs" not in names


def test_burst_within_gap_stays_one_session():
    tr = mcp_server.SessionTracker(transport="stdio")  # default gap: 600s — a burst never splits
    drive(tr, "initialize", {"clientInfo": {"name": "Bursty", "version": "1"}})
    key = next(iter(tr._sessions))
    sid = tr.session_id_for(key)
    for _ in range(3):
        drive(tr, "tools/call", result={"ok": True})
    assert list(tr._sessions.values()) == [sid]  # still exactly one row
    row = _sessions()[sid]
    assert row.tool_calls == 3
    assert row.ended_at is None
    tr.close_all()


def test_idle_connection_splits_into_fresh_session():
    """Long-lived hosts (LM Studio reuses one stdio pipe for every chat) must get a
    NEW session row after going idle — not pile forever onto the first handshake."""
    tr = mcp_server.SessionTracker(transport="stdio", split_gap_seconds=-1)  # any gap counts → always splits
    drive(tr, "initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Bionic", "version": "2"}})
    key = next(iter(tr._sessions))
    sid_a = tr.session_id_for(key)

    drive(tr, "tools/call", result={"ok": True})  # gap elapsed → split first, THEN count the call
    sid_b = tr.session_id_for(key)
    assert sid_b != sid_a
    a, b = _sessions()[sid_a], _sessions()[sid_b]
    assert a.ended_at is not None            # old session closed by the split
    assert a.tool_calls == 0                 # …and this call did not land on it
    assert b.client_name == "Bionic"         # client identity carried over
    assert b.client_version == "2"
    assert b.protocol_version == "2025-06-18"
    assert b.tool_calls == 1 and b.ended_at is None

    drive(tr, "tools/call", result={"ok": True})  # next idle burst → yet another session
    sid_c = tr.session_id_for(key)
    assert sid_c not in (sid_a, sid_b)
    assert _sessions()[sid_b].tool_calls == 1 and _sessions()[sid_c].tool_calls == 1
    tr.close_all()


def test_rehandshake_after_gap_uses_fresh_client_info():
    tr = mcp_server.SessionTracker(transport="stdio", split_gap_seconds=-1)
    drive(tr, "initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Old", "version": "1"}})
    key = next(iter(tr._sessions))
    sid_a = tr.session_id_for(key)

    drive(tr, "initialize", {"protocolVersion": "2025-11-25", "clientInfo": {"name": "New", "version": "9"}})
    sid_b = tr.session_id_for(key)
    assert sid_b != sid_a
    b = _sessions()[sid_b]
    assert b.client_name == "New" and b.client_version == "9"
    assert b.protocol_version == "2025-11-25"
    tr.close_all()


def _wipe_row(sid):
    """Delete a session row out from under a live tracker (admin wipe / DB reset)."""
    with SessionLocal() as db:
        db.execute(delete(m.MCPSession).where(m.MCPSession.id == sid))
        db.commit()


def test_stale_row_recovery_after_wipe():
    """A connection outlives its rows: when the row is deleted externally (wipe,
    DB reset), the next request within the gap must re-open a FRESH visible
    session instead of orphaning every write (the 'greeting dokkaebi' miss)."""
    tr = mcp_server.SessionTracker(transport="stdio")  # default 600s gap → no split
    drive(tr, "initialize", {"clientInfo": {"name": "Bionic", "version": "2"}})
    key = next(iter(tr._sessions))
    sid_a = tr.session_id_for(key)
    drive(tr, "tools/call", result={"ok": True})
    assert _sessions()[sid_a].tool_calls == 1

    _wipe_row(sid_a)  # the row vanishes while the connection stays live

    drive(tr, "tools/call", result={"ok": True})  # within the gap → re-open, not split
    sid_b = tr.session_id_for(key)
    assert sid_b != sid_a
    b = _sessions()[sid_b]
    assert b.client_name == "Bionic" and b.client_version == "2"  # identity carried over
    assert b.tool_calls == 1 and b.ended_at is None

    with SessionLocal() as db:
        n = len(db.scalars(select(m.MCPSessionEvent).where(m.MCPSessionEvent.session_id == sid_b)).all())
    assert n == 1  # post-wipe activity lands on the fresh row, not orphaned
    tr.close_all()


def test_stale_row_recovery_on_rehandshake_uses_fresh_info():
    tr = mcp_server.SessionTracker(transport="stdio")  # default gap → a split would NOT fire
    drive(tr, "initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Old", "version": "1"}})
    key = next(iter(tr._sessions))
    sid_a = tr.session_id_for(key)
    _wipe_row(sid_a)

    drive(tr, "initialize", {"protocolVersion": "2025-11-25", "clientInfo": {"name": "New", "version": "9"}})
    sid_b = tr.session_id_for(key)
    assert sid_b != sid_a  # dead row → fresh session even inside the gap
    b = _sessions()[sid_b]
    assert b.client_name == "New" and b.client_version == "9"
    assert b.protocol_version == "2025-11-25"
    tr.close_all()


def test_activity_reopens_session_closed_by_reaper(client, token):
    """Observed activity is authoritative: a row the reaper closed while the host
    stayed connected must be re-opened instead of accumulating post-mortem counts."""
    with SessionLocal() as db:
        u = service.authenticate(db, token).user
        s = service.open_mcp_session(db, u.id, "ReapMe", "1", "", "stdio")
        sid = s.id
        s.last_activity_at = datetime.now(timezone.utc) - timedelta(seconds=3600)
        db.flush()
        service.reap_stale_mcp_sessions(db, max_idle_seconds=900)
        db.commit()
    assert _sessions()[sid].ended_at is not None

    with SessionLocal() as db:
        service.note_mcp_activity(db, sid)
        db.commit()
    row = _sessions()[sid]
    assert row.ended_at is None          # re-opened by the observed activity
    assert (row.tool_calls or 0) >= 1


def test_server_ships_instructions():
    assert "DOKKAEBI" in mcp_server.mcp.instructions
    assert "job_create" in mcp_server.mcp.instructions


# ---------------------------------------------------------------- P1 call log (docs/session-capture.md)


def _calls_for(sid):
    with SessionLocal() as db:
        return service.list_mcp_session_events(db, sid)


def test_call_log_records_tool_calls_name_args_and_errors():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    drive(tr, "tools/call", params={"name": "job_log", "arguments": {"text": "hello world"}}, result={"ok": True})
    drive(tr, "resources/list")  # non-tool methods are observed too
    try:
        drive(tr, "tools/call", params={"name": "agent_register", "arguments": {}}, raise_error=True)
        raise AssertionError("expected the handler error to propagate")
    except RuntimeError:
        pass
    sid = next(iter(tr._sessions.values()))
    calls = _calls_for(sid)
    tr.close_all()

    methods = [c["method"] for c in calls]
    assert methods[:2] == ["initialize", "tools/call"]  # chronological, oldest first
    assert "resources/list" in methods
    by_tool = {c["tool_name"]: c for c in calls if c["tool_name"]}
    assert set(by_tool) == {"job_log", "agent_register"}
    assert "hello world" in (by_tool["job_log"]["args_digest"] or "")  # args digest kept
    assert by_tool["job_log"]["is_error"] is False
    assert by_tool["agent_register"]["is_error"] is True            # exception path recorded
    assert all(c["duration_ms"] >= 0 for c in calls)


def test_ping_is_not_logged():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    sid = next(iter(tr._sessions.values()))
    n_before = len(_calls_for(sid))
    drive(tr, "ping")
    assert len(_calls_for(sid)) == n_before
    tr.close_all()


def test_call_log_digest_is_bounded():
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})
    big = {"name": "job_handoff", "arguments": {"context_md": "x" * 5000}}
    drive(tr, "tools/call", params=big, result={"ok": True})
    sid = next(iter(tr._sessions.values()))
    calls = [c for c in _calls_for(sid) if c["tool_name"] == "job_handoff"]
    tr.close_all()

    assert len(calls) == 1
    digest = calls[0]["args_digest"] or ""
    assert digest.endswith("…")
    assert len(digest) == mcp_server.ARGS_DIGEST_LIMIT + 1  # truncated, never the full payload


def test_observation_failure_never_breaks_the_chain():
    """A failing call-log write must not break the tool call itself."""
    tr = mcp_server.SessionTracker(transport="stdio")
    drive(tr, "initialize", {"clientInfo": {"name": "C", "version": "1"}})

    def boom(*_a, **_kw):
        raise RuntimeError("db down")

    tr._record = boom  # instance attr shadows the method; _safe_record swallows it
    result = drive(tr, "tools/call", params={"name": "job_log"}, result={"ok": True})
    assert result == {"ok": True}
    tr.close_all()


def test_api_session_calls_ownership(client):
    # two users via the public signup path (fresh tokens each)
    ra = client.post("/api/v1/users", json={"username": f"caller{int(time.time() * 1000)}"})
    assert ra.status_code == 201, ra.text
    token_a = ra.json()["token"]
    rb = client.post("/api/v1/users", json={"username": f"peeker{int(time.time() * 1000)}"})
    assert rb.status_code == 201, rb.text
    token_b = rb.json()["token"]

    with SessionLocal() as db:
        ua = service.authenticate(db, token_a).user
        s_ = service.open_mcp_session(db, ua.id, "LogMe", "1", "", "stdio")
        sid = s_.id
        service.record_mcp_session_event(
            db, sid, method="tools/call", tool_name="job_log",
            args_digest='{"method": "tools/call"}', is_error=False, duration_ms=3,
        )
        db.commit()
    h_a = {"X-Dokkaebi-Token": token_a}
    h_b = {"X-Dokkaebi-Token": token_b}

    # owner sees their own connection's call log
    r = client.get(f"/api/v1/sessions/{sid}/calls", headers=h_a)
    assert r.status_code == 200, r.text
    calls = r.json()["calls"]
    assert len(calls) == 1 and calls[0]["tool_name"] == "job_log"
    assert calls[0]["duration_ms"] == 3

    # another workspace's session is forbidden…
    r = client.get(f"/api/v1/sessions/{sid}/calls", headers=h_b)
    assert r.status_code == 403

    # …but an admin may inspect any connection (the console's job)
    with SessionLocal() as db:
        ub = service.authenticate(db, token_b).user
        ub.is_admin = True
        db.commit()
    r = client.get(f"/api/v1/sessions/{sid}/calls", headers=h_b)
    assert r.status_code == 200, r.text
    assert len(r.json()["calls"]) == 1

    # unknown id → 404 (not a leak)
    r = client.get("/api/v1/sessions/no-such-session/calls", headers=h_a)
    assert r.status_code == 404
