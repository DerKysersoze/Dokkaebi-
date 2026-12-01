"""End-to-end lifecycle tests: attribution, handoff, resume, in-house review,
digest, search, per-user isolation."""

import time

DIFF_V1 = """--- a/src/retry.py
+++ b/src/retry.py
@@ -1,3 +1,6 @@
+def backoff(attempt):
+    return 2 ** attempt
"""


def test_full_lifecycle(client, h):
    # agents
    r = client.post("/api/v1/agents", json={"name": "scout", "provider": "anthropic", "model": "claude-sonnet-4"}, headers=h)
    assert r.status_code == 201, r.text
    scout = r.json()
    r = client.post("/api/v1/agents", json={"name": "finisher", "provider": "openai", "model": "gpt-4o"}, headers=h)
    assert r.status_code == 201
    finisher = r.json()

    # job
    r = client.post(
        "/api/v1/jobs",
        json={"agent_id": scout["id"], "task": "Add exponential backoff to retry client", "repo": "acme/http-client"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["agent"]["name"] == "scout"
    assert job["user"]

    # events
    for text, etype in [
        ("Decided: full-jitter exponential backoff", "decision"),
        ("Implemented RetryPolicy", "progress"),
        ("Tests: 9 passed, 2 failed", "error"),
    ]:
        r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": text, "type": etype}, headers=h)
        assert r.status_code == 200, r.text

    # code proposal + handoff
    r = client.post(f"/api/v1/jobs/{job['id']}/code", json={"title": "Add RetryPolicy", "diff": DIFF_V1}, headers=h)
    assert r.status_code == 201, r.text
    change = r.json()

    r = client.post(
        f"/api/v1/jobs/{job['id']}/handoff",
        json={"context_md": "# Context\n\n## Goal\nbackoff\n", "summary_note": "jitter missing"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 1

    # human review: request changes
    r = client.patch(f"/api/v1/code/{change['change_id']}", json={"action": "request_changes", "comment": "add jitter"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "changes_requested"

    # resume surface
    r = client.get(f"/api/v1/jobs/{job['id']}/context", headers=h)
    assert r.status_code == 200
    ctx = r.json()
    assert ctx["snapshot_version"] == 1
    assert "backoff" in ctx["context_md"]
    assert ctx["code_change"]["status"] == "changes_requested"
    assert ctx["job"]["agent"]["name"] == "scout"
    assert len(ctx["last_events"]) >= 4
    assert ctx["handoff_chain"][0]["version"] == 1

    # second agent continues and completes
    r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": "Added full jitter per review", "type": "progress"}, headers=h)
    assert r.status_code == 200
    r = client.post(f"/api/v1/jobs/{job['id']}/complete", json={"summary_note": "done"}, headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "completed"

    # board data
    r = client.get("/api/v1/jobs", headers=h)
    jobs = r.json()["jobs"]
    j = next(x for x in jobs if x["id"] == job["id"])
    assert j["status"] == "completed"
    assert j["headline"]  # template digest always present
    assert j["agent"]["provider"] == "anthropic"
    assert j["code_change"]["title"] == "Add RetryPolicy"

    # search with attribution
    r = client.post("/api/v1/search", json={"query": "jitter"}, headers=h)
    assert r.status_code == 200
    results = r.json()["results"]
    assert results and results[0]["agent"] == "scout"

    # per-user isolation: another user cannot see this job
    r2 = client.post("/api/v1/users", json={"username": f"mallory{int(time.time() * 1000)}"})
    assert r2.status_code == 201
    h2 = {"X-Dokkaebi-Token": r2.json()["token"]}
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=h2).status_code == 403
    assert client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": "sneak"}, headers=h2).status_code == 403


def test_agent_scoping_across_users(client, h):
    r = client.post("/api/v1/agents", json={"name": "shared-name", "provider": "custom"}, headers=h)
    assert r.status_code == 201
    mine = r.json()

    r2 = client.post("/api/v1/users", json={"username": f"bob{int(time.time() * 1000)}"})
    h2 = {"X-Dokkaebi-Token": r2.json()["token"]}

    # bob registers the same agent name under his own user — no collision
    r3 = client.post("/api/v1/agents", json={"name": "shared-name", "provider": "custom"}, headers=h2)
    assert r3.status_code == 201
    assert r3.json()["id"] != mine["id"]

    # but bob cannot use alice's agent id
    r4 = client.post("/api/v1/jobs", json={"agent_id": mine["id"], "task": "nope"}, headers=h2)
    assert r4.status_code == 403


def test_login_reissue(client, h):
    r = client.post("/api/v1/users", json={"username": "reissuer"})
    assert r.status_code == 201
    first = r.json()["token"]
    # 2026-11-29 model (docs/auth-redesign-plan.md §4.2): login simply issues a
    # fresh session token — no 409 (the one-live-token rule is gone), and the
    # existing token keeps working untouched (tokens coexist; revocation — not
    # expiry — is the management unit now).
    r = client.post("/api/v1/users", json={"username": "reissuer"})
    assert r.status_code == 201, r.text
    second = r.json()["token"]
    assert second != first
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": first}).status_code == 200
    assert client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": second}).status_code == 200


def test_tools_endpoint_and_contract(client):
    r = client.get("/api/v1/tools")
    assert r.status_code == 200
    names = {t["name"] for t in r.json()}
    assert {"job_log", "context_get", "code_propose", "job_handoff"} <= names

    # MCP tool functions must not accept params outside the canonical schemas
    import inspect

    import dokkaebi_mcp.server as mcp_server_mod
    from core import schemas as s
    from core.tools import TOOLS

    mapping = {
        "agent_register": s.AgentRegister,
        "job_create": s.JobCreate,
        "job_log": s.JobLog,
        "job_message": s.JobMessage,
        "job_status": s.JobStatusUpdate,
        "job_handoff": s.Handoff,
        "job_complete": s.JobClose,
        "job_fail": s.JobFail,
        "context_get": s.ContextGet,
        "context_search": s.SearchParams,
        "query_ask": s.AskParams,
        "code_propose": s.CodePropose,
    }
    # REST puts the job id in the URL path for these; MCP tools take it as a param.
    path_id_tools = {"job_status"}
    assert "query_ask" in TOOLS
    assert "query_ask" in names
    for name, model in mapping.items():
        assert name in TOOLS, f"missing TOOLS entry for {name}"
        fn = getattr(mcp_server_mod, name, None)
        assert fn is not None, f"mcp tool function missing: {name}"
        params = set(inspect.signature(fn).parameters)
        fields = set(model.model_fields) | ({"job_id"} if name in path_id_tools else set())
        assert params <= fields, f"{name}: MCP params {params - fields} not in schema {name}"


def test_semantic_search_and_ask(client, h):
    r = client.post("/api/v1/agents", json={"name": "sem", "provider": "ollama"}, headers=h)
    assert r.status_code == 201, r.text
    agent = r.json()
    r = client.post("/api/v1/jobs", json={"agent_id": agent["id"], "task": "websocket reconnect tuning"}, headers=h)
    assert r.status_code == 201, r.text
    job = r.json()
    r = client.post(
        f"/api/v1/jobs/{job['id']}/events",
        json={"job_id": job["id"], "type": "progress", "text": "Tuned websocket reconnect: exponential backoff with jitter, cap 30s"},
        headers=h,
    )
    assert r.status_code in (200, 201), r.text

    # Drain the async embed queue exactly like the worker does.
    from worker import main as worker_main

    while worker_main.process_one():
        pass

    # Semantic layer surfaces with match="semantic" + a score.
    r = client.post("/api/v1/search", json={"query": "reconnect backoff jitter"}, headers=h)
    assert r.status_code == 200, r.text
    rows = r.json()["results"]
    assert any(x.get("match") == "semantic" and x.get("score") for x in rows), rows

    # NL ask: offline fallback still returns a grounded answer + cited sources.
    r = client.post("/api/v1/query", json={"question": "what did we do about the reconnect jitter?"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"]
    assert body["sources"], "expected cited sources"
    assert any(s["job_id"] == job["id"] for s in body["sources"]), body["sources"]


# ------------------------------------------------------------------ P2 conversation capture (docs/session-capture.md)


_MIRROR_N = 0


def _mirror_job(client, h):
    global _MIRROR_N
    _MIRROR_N += 1
    r = client.post("/api/v1/agents", json={"name": f"mirror{int(time.time() * 1000)}{_MIRROR_N}", "provider": "custom"}, headers=h)
    assert r.status_code == 201, r.text
    agent = r.json()
    r = client.post("/api/v1/jobs", json={"agent_id": agent["id"], "task": "Mirror a conversation"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_p2_conversation_roundtrip(client, h):
    job = _mirror_job(client, h)

    # user asks → mirrored; assistant replies → mirrored (P2 contract)
    r = client.post(f"/api/v1/jobs/{job['id']}/messages", json={"job_id": job["id"], "role": "user", "text": "Why is the retry jittery?"}, headers=h)
    assert r.status_code == 201, r.text
    seq_user = r.json()["seq"]
    r = client.post(f"/api/v1/jobs/{job['id']}/messages", json={"job_id": job["id"], "role": "assistant", "text": "Full jitter not applied — fixing."}, headers=h)
    assert r.status_code == 201, r.text

    # lands on the timeline with role in data; work events stream around it
    r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": "patched jitter", "type": "progress"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/jobs/{job['id']}", headers=h)
    evs = {e["seq"]: e for e in r.json()["events"]}
    assert evs[seq_user]["type"] == "message"
    assert evs[seq_user]["data"]["role"] == "user"

    # searchable — 'what did the user ask?' is answerable over the log
    r = client.post("/api/v1/search", json={"query": "jittery"}, headers=h)
    assert r.status_code == 200, r.text
    rows = r.json()["results"]
    assert any("retry" in (row["event"]["text"] or "") for row in rows), rows

    # closed jobs reject further mirrors (same rule as job_log)
    r = client.post(f"/api/v1/jobs/{job['id']}/complete", json={"summary_note": "done"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/v1/jobs/{job['id']}/messages", json={"job_id": job["id"], "role": "user", "text": "late"}, headers=h)
    assert r.status_code == 409

    # role is validated at the boundary (pydantic Literal → 422)
    job2 = _mirror_job(client, h)
    r = client.post(f"/api/v1/jobs/{job2['id']}/messages", json={"job_id": job2["id"], "role": "robot", "text": "nope"}, headers=h)
    assert r.status_code == 422


def test_p2_messages_do_not_distort_fingerprint(client, h):
    job = _mirror_job(client, h)

    # chatty: several mirrored turns before any work — the card must stay shape-clean
    for role in ("user", "assistant", "user"):
        r = client.post(f"/api/v1/jobs/{job['id']}/messages", json={"job_id": job["id"], "role": role, "text": f"turn as {role}"}, headers=h)
        assert r.status_code == 201, r.text
    r = client.get(f"/api/v1/jobs/{job['id']}", headers=h)
    fp = [e["kind"] for e in r.json()["fingerprint"]]
    assert fp == ["intake"], f"conversation mirrors leaked into the fingerprint: {fp}"

    # ...and real work still classifies normally afterwards
    r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": "did the thing", "type": "progress"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/jobs/{job['id']}", headers=h)
    fp = [e["kind"] for e in r.json()["fingerprint"]]
    assert fp == ["intake", "work"], f"expected intake+work after a real event: {fp}"


def test_p2_mcp_tool_surface(client):
    # job_message is on the shared tool surface (MCP + non-MCP function-calling)
    names = {t["name"] for t in client.get("/api/v1/tools").json()}
    assert "job_message" in names

    import inspect

    import dokkaebi_mcp.server as mcp_server_mod
    from core.tools import TOOLS

    assert "job_message" in TOOLS, "missing canonical tool description"
    fn = getattr(mcp_server_mod, "job_message", None)
    assert fn is not None, "mcp tool function missing: job_message"
    params = set(inspect.signature(fn).parameters)
    assert params <= {"job_id", "role", "text"}, f"unexpected MCP params: {params}"

    # the server instructions teach the mirroring contract to every client
    instr = mcp_server_mod.mcp.instructions or ""
    assert "job_message" in instr


# ------------------------------------------------------------------ human close path (detail-view Close job card, 2026-11-27)


def test_human_close_job_from_ui(client, h):
    """The detail-view Close job card posts the exact payloads below — orphaned /
    long-running jobs get a human close path over the same service as MCP
    (core/jobs.py complete_job / fail_job). Closed jobs are irreversible.

    Audit actor (2026-11-27): every close event also carries
    {manual, actor} — the REST close is the human card, so manual=True and
    actor is the authenticated principal (the MCP close is manual=False,
    pinned in tests/test_mcp_tool_errors.py)."""
    me = client.get("/api/v1/users/me", headers=h).json()["username"]

    # complete with an EMPTY summary note (the UI's default when no note is typed)
    job = _mirror_job(client, h)
    r = client.post(f"/api/v1/jobs/{job['id']}/complete", json={"summary_note": ""}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    r = client.get(f"/api/v1/jobs/{job['id']}", headers=h)
    body = r.json()
    assert body["status"] == "completed" and body["progress"] == 100
    assert body["finished_at"]
    close_ev = next(e for e in body["events"] if (e["text"] or "").startswith("Completed."))
    assert close_ev["data"]["manual"] is True, close_ev
    assert close_ev["data"]["actor"] == me, close_ev
    assert body["headline"], "template digest must be generated on close"

    # complete WITH a note — the note lands on the timeline
    job2 = _mirror_job(client, h)
    r = client.post(f"/api/v1/jobs/{job2['id']}/complete", json={"summary_note": "orphaned — closed manually"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/jobs/{job2['id']}", headers=h)
    assert any("orphaned — closed manually" in (e["text"] or "") for e in r.json()["events"])

    # fail with a reason (UI requires one)
    job3 = _mirror_job(client, h)
    r = client.post(f"/api/v1/jobs/{job3['id']}/fail", json={"reason": "abandoned — agent session died"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed"
    r = client.get(f"/api/v1/jobs/{job3['id']}", headers=h)
    fail_ev = next(e for e in r.json()["events"] if "abandoned" in (e["text"] or ""))
    assert fail_ev["data"]["manual"] is True, fail_ev
    assert fail_ev["data"]["actor"] == me, fail_ev

    # fail with an empty reason still works (backend defaults the event text)
    job4 = _mirror_job(client, h)
    r = client.post(f"/api/v1/jobs/{job4['id']}/fail", json={"reason": ""}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed"

    # closed jobs are a 409 wall — complete AND fail refuse, in both directions
    r = client.post(f"/api/v1/jobs/{job['id']}/fail", json={"reason": "too late"}, headers=h)
    assert r.status_code == 409
    r = client.post(f"/api/v1/jobs/{job3['id']}/complete", json={"summary_note": "nope"}, headers=h)
    assert r.status_code == 409
