"""Phase 2 — the AGENT path for report requests (docs/reporting-area-plan.md §5).

The loop an MCP agent runs against a pending AI-summary request:

    report_requests_pending → report_request_get (claims it) → job_log into the
    pre-created producing job → report_feed_submit (TERMINAL: feeds + closes)

Covered here: the pending-list scoping (workspace + agent_id filter), the
request payload (bounded record + contract + claim), the full success loop
(feed flips to `fed`, model stamped, tokens copied, job auto-completed), the
hard rules (404 foreign / 409 already-fed / 409 zero-work with rollback /
422 caps / 403 foreign agent), and that a second close 409s by design.

Auth follows tests/test_mcp_tool_errors.py: the MCP surface uses an `mcp`-kind
token via DOKKAEBI_TOKEN (monkeypatched per test); REST assertions use the
session token.
"""

from datetime import datetime, timedelta, timezone

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import dokkaebi_mcp.server  # noqa: F401  (import registers the tools)
from dokkaebi_mcp.tools import agents as atools
from dokkaebi_mcp.tools import jobs as jtools
from dokkaebi_mcp.tools import reporting as rtools


@pytest.fixture()
def tok(client, monkeypatch):
    """A fresh user; MCP stdio mode authenticates via DOKKAEBI_TOKEN (an
    mcp-surface token — a session token would 401 on the MCP surface).
    Returns the SESSION token for REST-side assertions."""
    import uuid

    r = client.post("/api/v1/users", json={"username": f"rep-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    session_tok = r.json()["token"]
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": session_tok}).json()["token"]
    monkeypatch.setenv("DOKKAEBI_TOKEN", mcp_tok)
    return session_tok


def _h(session_tok):
    return {"X-Dokkaebi-Token": session_tok}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _range(hours_back=6):
    now = datetime.now(timezone.utc)
    return now - timedelta(hours=hours_back), now


def _setup(client, session_tok, agent_name="board-agent", project="rep-area"):
    """A workspace with board content: agent + project + one work job that
    has a logged event (so the ludicrous record has something in it)."""
    h = _h(session_tok)
    r = client.post(
        "/api/v1/agents",
        json={"name": agent_name, "provider": "lmstudio", "model": "test-model-12b"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    board_agent = r.json()["id"]

    r = client.post("/api/v1/projects", json={"name": project, "goal": "Ship it"}, headers=h)
    assert r.status_code == 201, r.text

    r = client.post(
        "/api/v1/jobs",
        json={"agent_id": board_agent, "task": "board work inside the project", "project": project},
        headers=h,
    )
    assert r.status_code == 201, r.text
    board_job = r.json()["id"]

    r = client.post(
        f"/api/v1/jobs/{board_job}/events",
        json={"job_id": board_job, "type": "progress", "text": "shipped the board surface — marker phrase zebra-quantum"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return board_agent, board_job


def _request(client, session_tok, project="rep-area"):
    """Open an AI-summary request over the last 6 hours (REST, the human path)."""
    r_from, r_to = _range()
    r = client.post(
        f"/api/v1/projects/{project}/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=_h(session_tok),
    )
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ pending list

def test_pending_list_scoping_and_agent_filter(client, tok):
    h = _h(tok)
    board_agent, _ = _setup(client, tok)

    # empty before the request exists
    assert rtools.report_requests_pending()["requests"] == []

    req = _request(client, tok)
    feed_id = req["id"]
    assert req["job_surface"] == "reporting"  # the producing job is surface-scoped

    # one pending now — with the project name and the producing job link
    r = rtools.report_requests_pending()
    assert [x["id"] for x in r["requests"]] == [feed_id]
    first = r["requests"][0]
    assert first["project"] == "rep-area"
    assert first["state"] == "requested"
    assert first["producing_job_id"] == req["job_id"]
    assert first["job_agent_id"] == board_agent

    # the agent_id filter: the producer's agent matches, a foreign one does not
    assert [x["id"] for x in rtools.report_requests_pending(agent_id=board_agent)["requests"]] == [feed_id]
    foreign_agent = client.post(
        "/api/v1/agents", json={"name": "other", "provider": "custom"}, headers=h
    ).json()["id"]
    assert rtools.report_requests_pending(agent_id=foreign_agent)["requests"] == []


def test_pending_list_drops_fed_requests(client, tok):
    _setup(client, tok)
    req = _request(client, tok)

    # complete the loop (see the success test) and the request must leave the list
    me = atools.agent_register(name="summarizer", provider="lmstudio", model="bionic-2")["agent_id"]
    r = rtools.report_request_get(req["id"])
    jtools.job_log(r["producing_job"]["id"], "summarized the record", type="note")
    rtools.report_feed_submit(req["id"], me, "One-sentence headline", {"done": "x"})

    assert rtools.report_requests_pending()["requests"] == []


# ------------------------------------------------------------------ request_get

def test_request_get_contents_and_claim(client, tok):
    _setup(client, tok)
    req = _request(client, tok)
    feed_id, job_id = req["id"], req["job_id"]

    r = rtools.report_request_get(feed_id)

    # meta + the archived record (the ludicrous full record, bounded + flagged)
    assert r["id"] == feed_id
    assert r["project"] == "rep-area"
    assert r["level"] == "ludicrous"
    assert r["source_report_id"] == req["source_report_id"]
    assert "zebra-quantum" in r["record"]  # the board job's activity is in the record
    assert r["record_truncated"] is False
    assert r["record_max_chars"] > 0
    assert r["state"] == "in_progress"  # READING CLAIMS the request

    # the pre-created producing job (log into it — never duplicate)
    assert r["producing_job"]["id"] == job_id
    assert "AI summary report" in r["producing_job"]["task"]
    assert r["producing_job"]["status"] == "active"

    # the contract the agent follows (steps + hard rules + limits)
    c = r["contract"]
    assert any("report_feed_submit" in step and "TERMINAL" in step for step in c["steps"])
    assert any("404" in rule for rule in c["hard_rules"])
    assert c["limits"]["headline_max"] == 300

    # the claim is visible on the REST feed view too (the live in-flight state)
    r = client.get(f"/api/v1/projects/rep-area/report-feed/{feed_id}", headers=_h(tok))
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "in_progress"


def test_request_get_record_is_bounded_and_flagged(client, tok, monkeypatch):
    _setup(client, tok)
    req = _request(client, tok)

    import core.reporting as reporting

    monkeypatch.setattr(reporting, "RECORD_MAX", 100)
    r = rtools.report_request_get(req["id"])
    assert r["record_truncated"] is True
    assert len(r["record"]) == 100


# ------------------------------------------------------------------ success loop

def test_full_loop_feed_in_and_terminal_close(client, tok):
    board_agent, _ = _setup(client, tok)
    req = _request(client, tok)
    feed_id, job_id = req["id"], req["job_id"]

    # the summarizing agent registers on the MCP surface (like a real session)
    me = atools.agent_register(name="summarizer", provider="lmstudio", model="bionic-2")["agent_id"]
    assert me != board_agent

    # 1) find it · 2) read it (claims) · 3) log the work · 4) report the counters
    pending = rtools.report_requests_pending()["requests"]
    assert pending and pending[0]["id"] == feed_id
    r = rtools.report_request_get(feed_id)
    assert r["state"] == "in_progress"
    assert "zebra-quantum" in r["record"]
    jtools.job_log(job_id, "condensed the ludicrous record with my own model", type="progress")
    jtools.job_status(job_id, progress=100, tokens_in=123, tokens_out=456, cost_usd=0.12)

    # 5) feed in — TERMINAL (feeds + closes the job in one transaction)
    out = rtools.report_feed_submit(feed_id, me, "Shipped the board surface; next: the feed UI.", {"done": "board", "next": "feed"})
    assert out["state"] == "fed"
    assert out["model"] == "lmstudio:bionic-2"
    assert out["tokens_in"] == 123 and out["tokens_out"] == 456
    assert out["cost_usd"] == 0.12
    assert out["job_closed"] is True

    # the feed entry on the REST surface: fed + stamped (attribution + provenance)
    r = client.get(f"/api/v1/projects/rep-area/report-feed/{feed_id}", headers=_h(tok))
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["state"] == "fed"
    assert f["fed_at"]
    assert f["agent_id"] == me
    assert f["model"] == "lmstudio:bionic-2"
    assert f["headline"] == "Shipped the board surface; next: the feed UI."
    assert f["details"] == {"done": "board", "next": "feed"}
    assert f["tokens_in"] == 123 and f["tokens_out"] == 456
    assert f["cost_usd"] == 0.12
    assert f["template"] is None  # reserved for the custom-MD phase

    # the producing job is completed (agent channel: manual=False + actor)
    r = client.get(f"/api/v1/jobs/{job_id}", headers=_h(tok))
    assert r.status_code == 200, r.text
    jv = r.json()
    assert jv["status"] == "completed"
    assert jv["progress"] == 100
    close_ev = next(e for e in jv["events"] if (e["text"] or "").startswith("Completed."))
    assert close_ev["data"]["manual"] is False
    assert "fed into the report feed" in close_ev["text"]

    # and it stays OUT of the work board (surface filter) — auditable by id only
    r = client.get("/api/v1/jobs", headers=_h(tok))
    assert job_id not in [j["id"] for j in r.json()["jobs"]]

    # the terminal contract: a second feed-in 409s, and job_complete 409s (closed)
    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(feed_id, me, "again")
    msg = str(ei.value)
    assert "409" in msg and "fed" in msg, msg
    with pytest.raises(ToolError) as ei:
        jtools.job_complete(job_id, summary_note="too late")
    assert "409" in str(ei.value), ei.value


def test_feed_submit_zero_work_409s_and_rolls_back(client, tok):
    """The zero-work guard survives the auto-close: feed-in on a job with no
    logged work 409s AND rolls back the whole feed (same transaction) — the
    agent logs the work and retries. Self-correcting by design."""
    _setup(client, tok)
    req = _request(client, tok)
    feed_id, job_id = req["id"], req["job_id"]
    me = atools.agent_register(name="summarizer", provider="lmstudio", model="bionic-2")["agent_id"]

    r = rtools.report_request_get(feed_id)  # claim
    assert r["producing_job"]["id"] == job_id

    # no job_log yet → the close inside feed_submit hits the hard rule
    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(feed_id, me, "no work behind this summary")
    msg = str(ei.value)
    assert "409" in msg and "no work logged" in msg, msg

    # the WHOLE feed rolled back: still in_progress, nothing stamped
    r = client.get(f"/api/v1/projects/rep-area/report-feed/{feed_id}", headers=_h(tok))
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "in_progress"
    assert r.json()["headline"] is None
    r = client.get(f"/api/v1/jobs/{job_id}", headers=_h(tok))
    assert r.json()["status"] == "active"  # the job is still open

    # log the work, retry — now it lands
    jtools.job_log(job_id, "summarized after all", type="note")
    out = rtools.report_feed_submit(feed_id, me, "One-sentence headline")
    assert out["state"] == "fed"
    r = client.get(f"/api/v1/jobs/{job_id}", headers=_h(tok))
    assert r.json()["status"] == "completed"


# ------------------------------------------------------------------ hard rules

def test_foreign_request_is_404_no_leak(client, tok):
    """Another user's request id is indistinguishable from an unknown one."""
    _setup(client, tok)
    req = _request(client, tok)

    # user B (fresh workspace) — their tools run under B's mcp token
    import uuid

    r = client.post("/api/v1/users", json={"username": f"repb-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    hb_tok = r.json()["token"]
    client.post("/api/v1/projects", json={"name": "rep-area", "goal": "g"}, headers=_h(hb_tok))

    # …but A's request id, under A's own token, is A's — the boundary is the
    # USER, so flip the env token to B for these two calls.
    import os

    saved = os.environ.get("DOKKAEBI_TOKEN")
    try:
        b_mcp = client.post("/api/v1/mcp-tokens", headers=_h(hb_tok)).json()["token"]
        os.environ["DOKKAEBI_TOKEN"] = b_mcp
        with pytest.raises(ToolError) as ei:
            rtools.report_request_get(req["id"])
        assert "404" in str(ei.value) and "report request not found" in str(ei.value), ei.value

        with pytest.raises(ToolError) as ei:
            rtools.report_feed_submit(req["id"], "whatever-agent", "stolen")
        assert "404" in str(ei.value) and "report request not found" in str(ei.value), ei.value
    finally:
        if saved is None:
            os.environ.pop("DOKKAEBI_TOKEN", None)
        else:
            os.environ["DOKKAEBI_TOKEN"] = saved

    # unknown ids 404 the same way (no existence leak either direction)
    with pytest.raises(ToolError) as ei:
        rtools.report_request_get("00000000-0000-0000-0000-000000000000")
    assert "404" in str(ei.value), ei.value


def test_feed_submit_caps_422_name_the_cap(client, tok):
    _setup(client, tok)
    req = _request(client, tok)
    me = atools.agent_register(name="summarizer", provider="lmstudio", model="bionic-2")["agent_id"]
    rtools.report_request_get(req["id"])  # claim (so the 422 is not shadowed by 404)

    # headline > 300
    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(req["id"], me, "x" * 301)
    msg = str(ei.value)
    assert "422" in msg and "headline" in msg, msg

    # details > 65,536 serialized
    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(req["id"], me, "ok headline", {"big": "x" * 65_536})
    msg = str(ei.value)
    assert "422" in msg and "details" in msg and "65,536" in msg, msg

    # still open afterwards (the rejection changed nothing)
    r = client.get(f"/api/v1/projects/rep-area/report-feed/{req['id']}", headers=_h(tok))
    assert r.json()["state"] == "in_progress"


def test_feed_submit_agent_ownership(client, tok):
    _setup(client, tok)
    req = _request(client, tok)
    rtools.report_request_get(req["id"])  # claim

    # unknown agent → 404
    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(req["id"], "00000000-0000-0000-0000-000000000000", "headline")
    msg = str(ei.value)
    assert "404" in msg and "agent not found" in msg, msg

    # another USER's agent → 403
    import uuid

    r = client.post("/api/v1/users", json={"username": f"repc-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    hc = _h(r.json()["token"])
    foreign_agent = client.post(
        "/api/v1/agents", json={"name": "c-agent", "provider": "custom"}, headers=hc
    ).json()["id"]

    with pytest.raises(ToolError) as ei:
        rtools.report_feed_submit(req["id"], foreign_agent, "headline")
    msg = str(ei.value)
    assert "403" in msg and "not your agent" in msg, msg


# ------------------------------------------------------------------ the prompt

def test_prompt_is_registered_and_renders():
    """The optional convenience prompt (LM Studio-style clients): static,
    argument-free instruction text pointing at the tools."""
    import asyncio

    from dokkaebi_mcp.instance import mcp

    assert "ai_summary_request" in mcp._prompt_manager._prompts
    out = asyncio.run(mcp.get_prompt("ai_summary_request"))
    text = out.messages[0].content
    text = text.text if hasattr(text, "text") else str(text)
    assert "report_requests_pending" in text
    assert "report_feed_submit" in text
    assert "Do NOT call" in text  # the terminal contract is in the prompt itself
