"""Workflow-aware card tests (docs/workflow-job-cards.md).

Unit: taxonomy, fingerprint derivation, type inference, facts, outcome lines.
API:   job_create.work_type, card fields in the board view, ?work_type= filter,
       fingerprint lifecycle (intake → … → result), template digest enrichment,
       handoff counts.
"""

from core import workflows as wf


# ---------------------------------------------------------------- unit: fingerprint

def test_classify_event_kinds():
    assert wf.classify_event("system", True, False) == "intake"
    assert wf.classify_event("system", False, True) == "system"
    assert wf.classify_event("error", False, True) == "blocker"
    assert wf.classify_event("decision", False, True) == "decision"
    assert wf.classify_event("handoff", False, True) == "handoff"
    assert wf.classify_event("artifact", False, True) == "artifacts"
    assert wf.classify_event("note", False, False) == "intake"
    assert wf.classify_event("note", False, True) == "note"
    assert wf.classify_event("progress", False, True) == "work"
    assert wf.classify_event("tool_call", False, True) == "work"


def test_bump_fingerprint_runs_and_cap():
    fp = []
    for kind in ["intake", "work", "work", "blocker", "work", "work", "result"]:
        fp = wf.bump_fingerprint(fp, kind)
    assert fp == [
        {"kind": "intake", "n": 1},
        {"kind": "work", "n": 2},
        {"kind": "blocker", "n": 1},
        {"kind": "work", "n": 2},
        {"kind": "result", "n": 1},
    ]
    # cap: 30 distinct runs collapse to 24, tail merged into one entry
    fp = []
    for i in range(30):
        fp = wf.bump_fingerprint(fp, "work" if i % 2 == 0 else "note")
    assert len(fp) == wf.FINGERPRINT_CAP
    assert fp[-1]["n"] > 1  # the tail was merged


def test_fingerprint_from_events_debug_story():
    events = [
        {"type": "system", "data": {}},        # job created → intake
        {"type": "note", "data": {"symptom": "drops"}},
        {"type": "progress", "data": {}},
        {"type": "error", "data": {"why_failed": "x"}},
        {"type": "progress", "data": {"root_cause": "y"}},
        {"type": "decision", "data": {}},
        {"type": "system", "data": {}},        # close → result
    ]
    fp = wf.fingerprint_from_events(events)
    assert [e["kind"] for e in fp] == ["intake", "work", "blocker", "work", "decision", "result"]
    assert sum(e["n"] for e in fp) == len(events)


def test_mark_result_only_touches_the_tail():
    fp = [{"kind": "work", "n": 3}, {"kind": "system", "n": 1}]
    out = wf.mark_result(fp)
    assert out[-1] == {"kind": "result", "n": 1}
    assert out[0] == {"kind": "work", "n": 3}


# ---------------------------------------------------------------- unit: inference

def test_infer_work_type_by_data_keys():
    assert wf.infer_work_type(None, [{"data": {"root_cause": "x"}}], False) == "debug"
    assert wf.infer_work_type(None, [{"data": {"sources": 5}}], False) == "research"
    assert wf.infer_work_type(None, [{"data": {"draft": 2, "words": 900}}], False) == "writing"
    assert wf.infer_work_type(None, [{"data": {"rows": 12000}}], False) == "data"
    assert wf.infer_work_type(None, [{"data": {"runs_ok": 3, "runs_failed": 1}}], False) == "ops"
    assert wf.infer_work_type(None, [{"data": {"verdict": "pass", "items": 12}}], False) == "review"
    assert wf.infer_work_type(None, [{"data": {"tickets": 5}}], False) == "support"
    assert wf.infer_work_type(None, [{"data": {"subtasks": 6}}], False) == "planning"
    # a diff/review without workflow facts reads as code
    assert wf.infer_work_type(None, [{"data": {"files": 2}}], True) == "code"
    # and with no signal at all: custom
    assert wf.infer_work_type(None, [{"data": {}}], False) == "custom"


def test_infer_declared_wins():
    events = [{"data": {"sources": 7}}]
    assert wf.infer_work_type("debug", events, False) == "debug"
    assert wf.infer_work_type("nonsense", events, False) == "research"  # invalid → fall through


def test_review_beats_research_when_verdict_present():
    events = [{"data": {"sources": 3, "verdict": "pass", "items": 10}}]
    assert wf.infer_work_type(None, events, False) == "review"


# ---------------------------------------------------------------- unit: facts & outcome

def test_extract_facts_newest_wins_canonical_order():
    events = [
        {"data": {"draft": 1, "words": 800}},
        {"data": {"draft": 2, "words": 1240, "sections": 9}},
    ]
    facts = wf.extract_facts(events, "writing")
    assert [f["key"] for f in facts] == ["words", "draft", "sections"]
    assert facts[0]["value"] == "1240"
    assert facts[1]["value"] == "2"


def test_extract_facts_list_becomes_count():
    facts = wf.extract_facts([{"data": {"sources": ["a", "b", "c"]}}], "research")
    src = [f for f in facts if f["key"] == "sources"][0]
    assert src["value"] == "3"


def test_outcome_lines():
    mk = lambda **kw: [{"key": k, "value": str(v)} for k, v in kw.items()]
    assert wf.outcome_line("debug", mk(root_cause="missing PATH", smoke_call="smoke"), "completed") == \
        "Root cause: missing PATH · fix verified"
    assert wf.outcome_line("research", mk(sources=7, findings=3, confidence="high"), "completed") == \
        "7 sources · 3 findings · confidence: high"
    assert wf.outcome_line("writing", mk(draft=2, words=1240), "completed") == "Draft 2 · 1240 words"
    assert wf.outcome_line("ops", mk(runs_ok=3, runs_failed=1), "completed") == "3/4 runs ok"
    assert wf.outcome_line("review", mk(items=12, verdict="pass", findings=2), "completed") == \
        "12 items · verdict: pass · 2 findings"
    assert wf.outcome_line("support", mk(tickets=5, resolved=4), "completed") == "5 tickets · 4 resolved"
    assert wf.outcome_line("code", mk(files=2, additions=42, deletions=9), "completed") == \
        "2 files · +42/−9"
    assert wf.outcome_line("planning", mk(subtasks=6, decisions=3, open_questions=2), "completed") == \
        "6 subtasks · 3 decisions · 2 open"
    assert wf.outcome_line("data", mk(dataset="events", rows=12000, metrics=4), "completed") == \
        "events · 12000 rows · 4 metrics"
    assert wf.outcome_line("custom", mk(label="QA sweep"), "completed") == "QA sweep"
    assert wf.outcome_line("debug", [], "completed") is None  # nothing known → keep the headline


def test_progress_labels():
    mk = lambda **kw: [{"key": k, "value": str(v)} for k, v in kw.items()]
    assert wf.progress_label("research", mk(sources=3)) == "3 sources"
    assert wf.progress_label("writing", mk(draft=2)) == "draft 2"
    assert wf.progress_label("ops", mk(runs_ok=3, runs_failed=1)) == "3/4 runs ok"
    assert wf.progress_label("support", mk(resolved=4, tickets=5)) == "4/5 resolved"
    assert wf.progress_label("review", mk(items=8)) == "8 items"
    assert wf.progress_label("code", mk(files=2)) is None  # percent types keep the bar
    assert wf.progress_label("research", []) is None


def test_work_card_prefers_digest_then_falls_back():
    digest = {"work_type": "research", "facts": {"sources": 7}, "outcome": "7 sources · 3 findings"}
    card = wf.work_card(None, [], False, digest, "completed", [{"kind": "intake", "n": 1}])
    assert card["work_type"] == "research"
    assert card["outcome"] == "7 sources · 3 findings"
    assert card["facts"][0]["key"] == "sources"
    # no digest at all → deterministic derivation from the log
    card = wf.work_card(None, [{"data": {"root_cause": "lock"}}], False, None, "active", None)
    assert card["work_type"] == "debug"
    assert card["outcome"].startswith("Root cause: lock")
    assert card["fingerprint"] == []


def test_facts_to_list_dict_ordering():
    out = wf.facts_to_list("writing", {"words": 900, "draft": 1})
    assert [f["key"] for f in out] == ["words", "draft"]
    assert wf.facts_to_list("writing", "garbage") == []


# ---------------------------------------------------------------- api

def test_create_job_work_type_declared_and_rejected(client, h):
    r = client.post("/api/v1/agents", json={"name": "w1", "provider": "custom"}, headers=h)
    assert r.status_code == 201
    agent = r.json()["id"]

    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t", "work_type": "debug"}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["work_type"] == "debug"
    # the job-creation event opens the stream as intake
    assert r.json()["fingerprint"] == [{"kind": "intake", "n": 1}]

    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t", "work_type": "vibes"}, headers=h)
    assert r.status_code == 400
    assert "work_type" in r.text


def test_card_fields_inferred_and_filtered(client, h):
    r = client.post("/api/v1/agents", json={"name": "w2", "provider": "custom"}, headers=h)
    agent = r.json()["id"]

    # no declared type — the log must tell the story (debug)
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "Fix flaky heartbeat"}, headers=h)
    job = r.json()
    for text, etype, data in [
        ("Heartbeat drops under load", "note", {"symptom": "drops under load"}),
        ("Lock ordering looks clean", "error", {"why_failed": "deadlock theory"}),
        ("Claim poll holds the row lock past the heartbeat window", "progress", {"root_cause": "unbounded claim lock"}),
        ("Bounded the claim query", "decision", {"why": "timeout"}),
        ("20 min load: 0 drops", "progress", {"smoke_call": "load-20min"}),
    ]:
        r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": text, "type": etype, "data": data}, headers=h)
        assert r.status_code == 200

    r = client.get("/api/v1/jobs", headers=h)
    row = [j for j in r.json()["jobs"] if j["id"] == job["id"]][0]
    assert row["work_type"] == "debug"
    # the opening symptom note joins the intake run (same rule as derivePhases)
    assert [e["kind"] for e in row["fingerprint"]] == ["intake", "blocker", "work", "decision", "work"]
    assert any(f["key"] == "root_cause" for f in row["facts"])
    assert row["outcome"].startswith("Root cause: unbounded claim lock")
    assert "fix verified" in row["outcome"]
    assert row["handoff_count"] == 0

    # filter covers inferred types too
    r = client.get("/api/v1/jobs?work_type=debug", headers=h)
    assert [j["id"] for j in r.json()["jobs"]] == [job["id"]]
    r = client.get("/api/v1/jobs?work_type=research", headers=h)
    assert r.json()["jobs"] == []


def test_close_marks_result_and_digest_carries_workflow(client, h):
    r = client.post("/api/v1/agents", json={"name": "w3", "provider": "custom"}, headers=h)
    agent = r.json()["id"]
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "Write the runbook", "work_type": "writing"}, headers=h)
    job = r.json()
    r = client.post(
        f"/api/v1/jobs/{job['id']}/events",
        json={"job_id": job["id"], "text": "Draft 2", "type": "progress", "data": {"draft": 2, "words": 1240, "sections": 9}},
        headers=h,
    )
    assert r.status_code == 200

    r = client.post(f"/api/v1/jobs/{job['id']}/complete", json={"summary_note": "done"}, headers=h)
    assert r.status_code == 200

    r = client.get(f"/api/v1/jobs/{job['id']}", headers=h)
    v = r.json()
    assert v["fingerprint"][-1]["kind"] == "result"
    assert v["progress_label"] == "draft 2"
    assert "1240 words" in v["outcome"]

    # the template digest (no LLM in tests) carries the workflow fields
    r = client.get("/api/v1/jobs", headers=h)
    row = [j for j in r.json()["jobs"] if j["id"] == job["id"]][0]
    assert row["work_type"] == "writing"
    assert row["outcome"]


def test_latest_code_change_is_deterministic(client, h):
    """Two proposals in the same second must still resolve "latest" to the
    second one (regression: created_at tie-break used to be decided by UUID)."""
    r = client.post("/api/v1/agents", json={"name": "w5", "provider": "custom"}, headers=h)
    agent = r.json()["id"]
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t"}, headers=h)
    job = r.json()
    c1 = client.post(f"/api/v1/jobs/{job['id']}/code", json={"title": "v1", "diff": "--- a/x\n+++ b/x"}, headers=h).json()
    c2 = client.post(f"/api/v1/jobs/{job['id']}/code", json={"title": "v2", "diff": "--- a/y\n+++ b/y"}, headers=h).json()
    assert c2["version"] == c1["version"] + 1

    client.patch(f"/api/v1/code/{c1['change_id']}", json={"action": "request_changes"}, headers=h)
    client.patch(f"/api/v1/code/{c2['change_id']}", json={"action": "approve"}, headers=h)

    state = client.get(f"/api/v1/jobs/{job['id']}/code", headers=h).json()
    assert state["code_change"]["status"] == "approved"
    assert state["code_change"]["id"] == c2["change_id"]

    board = [j for j in client.get("/api/v1/jobs", headers=h).json()["jobs"] if j["id"] == job["id"]][0]
    assert board["code_change"]["status"] == "approved"


def test_handoff_count_on_board(client, h):
    r = client.post("/api/v1/agents", json={"name": "w4", "provider": "custom"}, headers=h)
    agent = r.json()["id"]
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "Backpressure research"}, headers=h)
    job = r.json()
    r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "text": "Surveyed options", "type": "progress", "data": {"sources": 7}}, headers=h)
    assert r.status_code == 200
    r = client.post(f"/api/v1/jobs/{job['id']}/handoff", json={"summary_note": "context"}, headers=h)
    assert r.status_code == 200

    r = client.get("/api/v1/jobs", headers=h)
    row = [j for j in r.json()["jobs"] if j["id"] == job["id"]][0]
    assert row["handoff_count"] == 1
    # handoff event reads as the handoff phase
    assert any(e["kind"] == "handoff" for e in row["fingerprint"])
