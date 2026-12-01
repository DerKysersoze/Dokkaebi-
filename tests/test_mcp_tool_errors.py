"""P1 — MCP tool failures must reach the MODEL as readable ToolError text.

Regression test for the 2026-11-25 "job_log is consistently broken server-side"
report: agents saw only the bare "Error executing tool job_log" because the code
raised RuntimeError, which the MCP SDK masks (mcp SDK tools/base.py:156 vs :161).
ToolError, by contrast, puts the message into the tool result so the agent can
self-correct. See docs/MCP_guardrails-plan.md Part 0.
"""

import uuid

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import dokkaebi_mcp.server  # noqa: F401  (import registers the tools)
from dokkaebi_mcp.instance import mcp
from dokkaebi_mcp.tools import agents as atools
from dokkaebi_mcp.tools import jobs as jtools


@pytest.fixture()
def tok(client, monkeypatch):
    """A fresh user; MCP stdio mode authenticates via DOKKAEBI_TOKEN.
    Q5 (plan §8.1): the env var now holds an MCP-SURFACE credential — a session
    token would 401 on the MCP surface (surface separation), so the fixture
    mints an mcp token from the fresh session. Returns the SESSION token for
    REST-side assertions (mcp tokens are REST-refused by design, 403)."""
    r = client.post("/api/v1/users", json={"username": f"p1-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    session_tok = r.json()["token"]
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": session_tok}).json()["token"]
    monkeypatch.setenv("DOKKAEBI_TOKEN", mcp_tok)
    return session_tok


def _make_job() -> str:
    # meta.no_log: these are deliberately log-free test jobs — the Compliance
    # contract's escape hatch for lightweight jobs (docs/skill-serving-plan.md §3),
    # so job_complete on the agent channel stays allowed while the tests exercise
    # error visibility, not the work-record rule (covered in test_skill_serving.py).
    r = atools.agent_register(name=f"agent-{uuid.uuid4().hex[:6]}", provider="test", model="m")
    r = jtools.job_create(agent_id=r["agent_id"], task="P1 error-visibility test", meta={"no_log": True})
    return r["job_id"]


def test_job_log_invented_type_is_readable(tok):
    """The exact failure from the bug report: agent sends type='work'."""
    job_id = _make_job()
    with pytest.raises(ToolError) as ei:
        jtools.job_log(job_id, "attempted with invented type", type="work")
    msg = str(ei.value)
    # The model must see the allowed values so it can correct itself.
    for kind in ("progress", "decision", "tool_call", "artifact", "error", "note"):
        assert kind in msg, msg


def test_job_log_on_completed_job_is_readable(tok):
    job_id = _make_job()
    assert jtools.job_complete(job_id, summary_note="done")["status"] == "completed"
    with pytest.raises(ToolError) as ei:
        jtools.job_log(job_id, "late event after completion")
    msg = str(ei.value)
    assert "job is completed" in msg
    assert "409" in msg


def test_mcp_close_event_is_agent_channel(client, tok):
    """Audit actor (goal 1, 2026-11-27): the close event records the channel
    + principal. MCP job_complete is the AGENT channel → manual=False with the
    authenticated actor named (the human detail-view Close-job card is the
    manual=True channel — pinned in tests/test_flow.py)."""
    job_id = _make_job()
    assert jtools.job_complete(job_id, summary_note="done")["status"] == "completed"
    me = client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": tok}).json()["username"]
    r = client.get(f"/api/v1/jobs/{job_id}", headers={"X-Dokkaebi-Token": tok})
    assert r.status_code == 200, r.text
    ev = next(e for e in r.json()["events"] if (e["text"] or "").startswith("Completed."))
    assert ev["data"]["manual"] is False, ev
    assert ev["data"]["actor"] == me, ev


def test_job_message_invented_role_is_readable(tok):
    job_id = _make_job()
    with pytest.raises(ToolError) as ei:
        jtools.job_message(job_id, role="system", text="x")
    msg = str(ei.value)
    assert "user" in msg and "assistant" in msg


def test_job_status_out_of_range_progress_is_readable(tok):
    job_id = _make_job()
    with pytest.raises(ToolError) as ei:
        jtools.job_status(job_id, progress=150)
    assert "progress" in str(ei.value).lower()


def test_job_status_invented_status_is_readable(tok):
    job_id = _make_job()
    with pytest.raises(ToolError) as ei:
        jtools.job_status(job_id, status="bogus")
    msg = str(ei.value).lower()
    assert "active" in msg or "paused" in msg


def test_missing_token_is_readable(monkeypatch):
    monkeypatch.delenv("DOKKAEBI_TOKEN", raising=False)
    with pytest.raises(ToolError) as ei:
        jtools.job_log("00000000-0000-0000-0000-000000000000", "x")
    assert "DOKKAEBI_TOKEN" in str(ei.value)


def _enum_of(prop: dict) -> list:
    """Enum values from a schema property — plain `enum`, or the
    `anyOf: [{enum...}, {null}]` shape pydantic emits for Optional[Literal]."""
    if "enum" in prop:
        return prop["enum"]
    for branch in prop.get("anyOf", []):
        if "enum" in branch:
            return branch["enum"]
    raise AssertionError(f"no enum in schema property: {prop}")


def test_tool_schemas_advertise_enum_values():
    """tools/list must show the allowed values so models stop guessing
    ('work', 'result', ...) — docs/MCP_guardrails-plan.md Part 0.3 (A3)."""
    job_log_schema = mcp._tool_input_schema("job_log")
    assert _enum_of(job_log_schema["properties"]["type"]) == [
        "progress", "decision", "tool_call", "artifact", "error", "note",
    ]
    job_message_schema = mcp._tool_input_schema("job_message")
    assert _enum_of(job_message_schema["properties"]["role"]) == ["user", "assistant"]
    context_search_schema = mcp._tool_input_schema("context_search")
    # filter over existing events: all nine kinds are legitimate filter values
    kinds = _enum_of(context_search_schema["properties"]["type"])
    assert "system" in kinds and "handoff" in kinds and "message" in kinds
