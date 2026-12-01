"""P2 — input size caps (docs/MCP_guardrails-plan.md Part 1.2, approved 2026-11-25).

Caps are character limits, each 12x-127x above the largest value ever logged in
the live DB — they stop accidents and floods, not normal work. Oversized input
must be rejected with a readable 422 (REST) / ToolError (MCP), never stored and
never a 500. SQLite enforces nothing at the column level; these app-layer caps
ARE the guard (Postgres would 500 on String(N) overflow instead).
"""

import uuid

import pytest

from core import schemas as s


@pytest.fixture()
def h(client):
    r = client.post("/api/v1/users", json={"username": f"p2-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    return {"X-Dokkaebi-Token": r.json()["token"]}


@pytest.fixture()
def job(client, h):
    r = client.post("/api/v1/agents", json={"name": f"agent-{uuid.uuid4().hex[:8]}"}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/jobs", json={"agent_id": r.json()["id"], "task": "P2 caps test"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------------------------------------------------------------- REST surface

def test_event_text_over_cap_is_422(client, h, job):
    r = client.post(f"/api/v1/jobs/{job}/events",
                    json={"job_id": job, "type": "progress", "text": "x" * (s.EVENT_TEXT_MAX + 1)}, headers=h)
    assert r.status_code == 422, r.text
    assert "16000" in r.text  # the cap itself, not a different 422


def test_event_text_at_cap_is_accepted(client, h, job):
    r = client.post(f"/api/v1/jobs/{job}/events",
                    json={"job_id": job, "type": "note", "text": "x" * s.EVENT_TEXT_MAX}, headers=h)
    assert r.status_code in (200, 201), r.text


def test_event_data_over_cap_is_422(client, h, job):
    r = client.post(f"/api/v1/jobs/{job}/events",
                    json={"job_id": job, "type": "progress", "text": "t", "data": {"blob": "y" * (s.EVENT_DATA_MAX + 1)}}, headers=h)
    assert r.status_code == 422, r.text
    assert "65,536" in r.text  # the cap itself, not a different 422


def test_job_create_task_over_cap_is_422(client, h):
    r = client.post("/api/v1/agents", json={"name": f"agent-{uuid.uuid4().hex[:8]}"}, headers=h)
    r = client.post("/api/v1/jobs",
                    json={"agent_id": r.json()["id"], "task": "z" * (s.TASK_MAX + 1)}, headers=h)
    assert r.status_code == 422, r.text


def test_job_create_meta_over_cap_is_422(client, h):
    r = client.post("/api/v1/agents", json={"name": f"agent-{uuid.uuid4().hex[:8]}"}, headers=h)
    r = client.post("/api/v1/jobs",
                    json={"agent_id": r.json()["id"], "task": "t", "meta": {"blob": "w" * (s.META_MAX + 1)}}, headers=h)
    assert r.status_code == 422, r.text


def test_job_create_repo_over_cap_is_422(client, h):
    r = client.post("/api/v1/agents", json={"name": f"agent-{uuid.uuid4().hex[:8]}"}, headers=h)
    r = client.post("/api/v1/jobs",
                    json={"agent_id": r.json()["id"], "task": "t", "repo": "r" * (s.REPO_BRANCH_MAX + 1)}, headers=h)
    assert r.status_code == 422, r.text


def test_agent_register_name_over_cap_is_422(client, h):
    r = client.post("/api/v1/agents", json={"name": "n" * (s.NAME_MAX + 1)}, headers=h)
    assert r.status_code == 422, r.text


def test_handoff_context_md_over_cap_is_422(client, h, job):
    r = client.post(f"/api/v1/jobs/{job}/handoff",
                    json={"context_md": "c" * (s.CONTEXT_MD_MAX + 1)}, headers=h)
    assert r.status_code == 422, r.text


def test_code_propose_title_over_cap_is_422(client, h, job):
    r = client.post(f"/api/v1/jobs/{job}/code",
                    json={"title": "t" * 256, "diff": "diff --git a/x b/x"}, headers=h)
    assert r.status_code == 422, r.text


def test_search_query_over_cap_is_422(client, h):
    r = client.post("/api/v1/search", json={"query": "q" * 501}, headers=h)
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------- MCP surface

def test_mcp_job_log_oversized_text_is_readable_tool_error(client, monkeypatch):
    """Same cap, MCP path: Pydantic ValidationError -> ToolError (P1) so the
    model reads the limit instead of getting 'Error executing tool job_log'."""
    from mcp.server.mcpserver.exceptions import ToolError
    from dokkaebi_mcp.tools import jobs as jtools

    from dokkaebi_mcp.tools import agents as atools
    r = client.post("/api/v1/users", json={"username": f"p2m-{uuid.uuid4().hex[:10]}"})
    assert r.status_code == 201, r.text
    # Q5 (plan §8.1): DOKKAEBI_TOKEN holds an MCP-surface credential — mint one
    mcp_tok = client.post("/api/v1/mcp-tokens", headers={"X-Dokkaebi-Token": r.json()["token"]}).json()["token"]
    monkeypatch.setenv("DOKKAEBI_TOKEN", mcp_tok)
    r = atools.agent_register(name=f"agent-{uuid.uuid4().hex[:6]}", provider="test", model="m")
    r = jtools.job_create(agent_id=r["agent_id"], task="P2 caps test")
    job_id = r["job_id"]

    with pytest.raises(ToolError) as ei:
        jtools.job_log(job_id, "x" * (s.EVENT_TEXT_MAX + 1))
    msg = str(ei.value)
    assert "text" in msg
    assert "16000" in msg  # the cap itself, readable by the model


# ---------------------------------------------------------------- schema unit checks

def test_caps_are_characters_not_bytes():
    # sanity: the constants the docs quote (Part 1.2 table)
    assert s.EVENT_TEXT_MAX == 16_000
    assert s.EVENT_DATA_MAX == 65_536
    assert s.META_MAX == 16_384
    assert s.CONTEXT_MD_MAX == 200_000
    assert s.TASK_MAX == 4_000
    assert s.DIFF_MAX == 262_144
    assert s.TAG_MAX == 64 and s.TAG_COUNT_MAX == 20
