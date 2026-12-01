"""Reporting surface (docs/reporting-area-plan.md) — Phase 1: the request
lifecycle, the surface-scoped producing job (hidden from board/rail/search,
auditable by id), the feed views, and the validation boundaries.

Timeframe contract (decision 6): user-selected from/to — smallest span
1 hour, max = all-time of project (the shared validator's 2-year span cap
is existing summarize_project behavior).
"""
from datetime import datetime, timedelta, timezone

from core import models as m
from core import service
from core.db import SessionLocal


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _setup(client, h, agent_name="tester", project="reporting-area", goal="Ship the reporting surface"):
    """A fresh workspace: agent + project + one ordinary work job with logged
    content (so the ludicrous record has something in it)."""
    r = client.post("/api/v1/agents", json={"name": agent_name, "provider": "custom", "model": "test-model"}, headers=h)
    assert r.status_code == 201, r.text
    agent_id = r.json()["id"]

    r = client.post("/api/v1/projects", json={"name": project, "goal": goal}, headers=h)
    assert r.status_code == 201, r.text

    r = client.post(
        "/api/v1/jobs",
        json={"agent_id": agent_id, "task": "board work inside the project", "project": project},
        headers=h,
    )
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]

    r = client.post(
        f"/api/v1/jobs/{job_id}/events",
        json={"job_id": job_id, "type": "progress", "text": "shipped the board surface — marker phrase zebra-quantum"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return agent_id, job_id


def _range(hours_back=6):
    """A valid user-selected timeframe ending at now (both <= now)."""
    now = datetime.now(timezone.utc)
    return now - timedelta(hours=hours_back), now


def test_ai_summary_request_lifecycle(client, h):
    _, _setup_job_id = _setup(client, h)
    r_from, r_to = _range()

    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    feed_id, job_id = body["id"], body["job_id"]

    # the feed row (append-only, state=requested)
    assert body["state"] == "requested"
    assert body["window"] == "custom"  # the bounds are the range (project_summaries convention)
    assert body["level"] == "ludicrous"  # the input level
    assert body["requester"]
    assert body["source_report_id"]
    assert body["producing_job_id"] == job_id
    assert body["headline"] is None
    assert body["details"] is None
    assert body["model"] is None
    assert body["template"] is None  # reserved for the custom-MD phase

    # the producing job is surface-scoped
    assert body["job_surface"] == "reporting"

    # the input — the ludicrous full record — is archived and reachable
    src = body["source_report"]
    assert src["level"] == "ludicrous"
    assert src["model"] == "structured"
    assert src["window"] == "custom"
    assert "ludicrous" in src["markdown"]
    assert src["job_count"] >= 1  # the board job's activity is in range

    # feed listing (newest first)
    r = client.get("/api/v1/projects/reporting-area/report-feed", headers=h)
    assert r.status_code == 200, r.text
    feed = r.json()["feed"]
    assert [f["id"] for f in feed] == [feed_id]

    # feed detail (full, with the source report)
    r = client.get(f"/api/v1/projects/reporting-area/report-feed/{feed_id}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == feed_id
    assert r.json()["source_report"]["id"] == body["source_report_id"]

    # ── the producing job is HIDDEN from board / rail / search ──
    board_job = _setup_job_id
    r = client.get("/api/v1/jobs", headers=h)
    ids = [j["id"] for j in r.json()["jobs"]]
    assert job_id not in ids
    assert board_job in ids  # the ordinary work job is still listed

    r = client.get("/api/v1/folders", headers=h)
    folder = next(f for f in r.json()["folders"] if f["name"] == "reporting-area")
    assert folder["jobs"] == 1  # only the work job counts — the reporting job is not board work

    r = client.post("/api/v1/search", json={"query": "AI-summary request created"}, headers=h)
    assert r.status_code == 200, r.text
    assert all(res["job_id"] != job_id for res in r.json()["results"])  # hidden from search
    # …and ordinary work is still searchable:
    r = client.post("/api/v1/search", json={"query": "zebra-quantum"}, headers=h)
    assert any(res["job_id"] == board_job for res in r.json()["results"])

    # ── …but still fully auditable by id ──
    r = client.get(f"/api/v1/jobs/{job_id}", headers=h)
    assert r.status_code == 200, r.text
    jv = r.json()
    assert jv["surface"] == "reporting"
    assert jv["project"] == "reporting-area"
    assert any("AI-summary request created" in (e["text"] or "") for e in jv["events"])


def test_default_agent_is_most_recently_used(client, h):
    """Omitting agent_id picks the user's most recently used agent."""
    r = client.post("/api/v1/agents", json={"name": "alpha", "provider": "custom"}, headers=h)
    a1 = r.json()["id"]
    r = client.post("/api/v1/agents", json={"name": "beta", "provider": "custom"}, headers=h)
    a2 = r.json()["id"]

    r = client.post("/api/v1/projects", json={"name": "p", "goal": "g"}, headers=h)
    assert r.status_code == 201, r.text

    r = client.post("/api/v1/jobs", json={"agent_id": a1, "task": "old job", "project": "p"}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/jobs", json={"agent_id": a2, "task": "newer job", "project": "p"}, headers=h)
    assert r.status_code == 201, r.text

    r_from, r_to = _range()
    r = client.post(
        "/api/v1/projects/p/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=h,
    )
    assert r.status_code == 201, r.text
    # the producing job is filed under the most recently used agent (beta)
    r = client.get(f"/api/v1/jobs/{r.json()['job_id']}", headers=h)
    assert r.json()["agent"]["id"] == a2


def test_validation_boundaries(client, h):
    _setup(client, h)

    # span < 1 hour (both <= now)
    now = datetime.now(timezone.utc)
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(now - timedelta(hours=2)), "range_to": _iso(now - timedelta(hours=1, minutes=30))},
        headers=h,
    )
    assert r.status_code == 400, r.text
    assert "1 hour" in r.json()["detail"]

    # range_to in the future
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(now), "range_to": _iso(now + timedelta(days=1))},
        headers=h,
    )
    assert r.status_code == 400, r.text
    assert "future" in r.json()["detail"]

    # from >= to
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(now - timedelta(hours=1)), "range_to": _iso(now - timedelta(hours=2))},
        headers=h,
    )
    assert r.status_code == 400, r.text

    # missing range_to (pydantic-required)
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(now - timedelta(hours=2))},
        headers=h,
    )
    assert r.status_code == 422, r.text

    # unknown project
    r_from, r_to = _range()
    r = client.post(
        "/api/v1/projects/nope/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=h,
    )
    assert r.status_code == 404, r.text

    # foreign agent_id
    r = client.post("/api/v1/agents", json={"name": "intruder-agent"}, headers=h)
    foreign = r.json()["id"]
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to), "agent_id": foreign},
        headers=h,
    )
    # (same workspace → it IS the user's agent, so this succeeds; the boundary
    # that matters is another USER's agent, covered by test_feed_isolation)
    assert r.status_code == 201, r.text


def test_no_agent_registered(client, h):
    r = client.post("/api/v1/projects", json={"name": "lonely", "goal": "g"}, headers=h)
    assert r.status_code == 201, r.text
    r_from, r_to = _range()
    r = client.post(
        "/api/v1/projects/lonely/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=h,
    )
    assert r.status_code == 400, r.text
    assert "no agent" in r.json()["detail"]


def test_feed_isolation_across_users(client, token):
    """The feed is per-user: user B sees nothing of user A's requests, and
    user A's agent id is 403 for user B's request (ownership boundary)."""
    # user A: full setup + request
    r = client.post("/api/v1/agents", json={"name": "a-agent", "provider": "custom"}, headers={"X-Dokkaebi-Token": token})
    a_agent = r.json()["id"]
    r = client.post("/api/v1/projects", json={"name": "shared-name", "goal": "g"}, headers={"X-Dokkaebi-Token": token})
    assert r.status_code == 201, r.text
    r_from, r_to = _range()
    r = client.post(
        "/api/v1/projects/shared-name/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers={"X-Dokkaebi-Token": token},
    )
    assert r.status_code == 201, r.text
    feed_id = r.json()["id"]

    # user B (fresh workspace, same project name — allowed: unique per owner)
    r = client.post("/api/v1/users", json={"username": f"b{int(datetime.now(timezone.utc).timestamp() * 1000)}"})
    assert r.status_code == 201, r.text
    hb = {"X-Dokkaebi-Token": r.json()["token"]}
    client.post("/api/v1/projects", json={"name": "shared-name", "goal": "g"}, headers=hb)

    # B's feed is empty; A's entry is invisible to B
    r = client.get("/api/v1/projects/shared-name/report-feed", headers=hb)
    assert r.status_code == 200, r.text
    assert r.json()["feed"] == []
    r = client.get(f"/api/v1/projects/shared-name/report-feed/{feed_id}", headers=hb)
    assert r.status_code == 404, r.text

    # B cannot name A's agent as producer
    r = client.post(
        "/api/v1/projects/shared-name/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to), "agent_id": a_agent},
        headers=hb,
    )
    assert r.status_code == 403, r.text

    # A still sees their feed
    r = client.get("/api/v1/projects/shared-name/report-feed", headers={"X-Dokkaebi-Token": token})
    assert [f["id"] for f in r.json()["feed"]] == [feed_id]


# ---------------------------------------------------------------- phase 4: the reaper
#
# The worker reaper (docs/reporting-area-plan.md §9 row 4): a request nobody
# picks up must not sit in `requested|in_progress` forever — after the
# threshold (default 1 h) it flips to `stalled` and its still-open producing
# job is failed (no orphan). Suite idiom: tests/test_mcp_sessions.py
# ::test_reap_closes_only_stale_sessions (service call + SessionLocal).


def _backdate(feed_id: str, job_id: str, hours: int) -> None:
    """Age a feed row AND its producing job past the threshold (the job's
    updated_at is the reaper's activity reference — both must be old)."""
    with SessionLocal() as db:
        db.get(m.ReportFeed, feed_id).created_at = datetime.now(timezone.utc) - timedelta(hours=hours)
        db.get(m.Job, job_id).updated_at = datetime.now(timezone.utc) - timedelta(hours=hours)
        db.commit()


def _feed_state(feed_id: str) -> str:
    with SessionLocal() as db:
        return db.get(m.ReportFeed, feed_id).state


def _request(client, h):
    r_from, r_to = _range()
    r = client.post(
        "/api/v1/projects/reporting-area/ai-summary",
        json={"range_from": _iso(r_from), "range_to": _iso(r_to)},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"], r.json()["job_id"]


def test_reap_stalls_stale_request_and_fails_its_job(client, h):
    """A stale `requested` row (agent never picked it up) flips to `stalled`,
    and its still-open producing job is failed with the stall reason — the
    fresh row on the same project is untouched."""
    _, _job_id = _setup(client, h)
    stale_id, stale_job = _request(client, h)
    fresh_id, fresh_job = _request(client, h)
    _backdate(stale_id, stale_job, hours=5)

    with SessionLocal() as db:
        n = service.reap_stalled_requests(db, max_stale_seconds=3600)
    assert n == 1  # only the stale row — the fresh one is untouched

    assert _feed_state(stale_id) == "stalled"
    assert _feed_state(fresh_id) == "requested"

    # the stalled request's producing job is failed (auditable — no orphan)
    r = client.get(f"/api/v1/jobs/{stale_job}", headers=h)
    assert r.status_code == 200, r.text
    jv = r.json()
    assert jv["status"] == "failed"
    assert any("stalled" in (e["text"] or "") for e in jv["events"])
    # …and the fresh request's job is still active
    r = client.get(f"/api/v1/jobs/{fresh_job}", headers=h)
    assert r.json()["status"] == "active"


def test_reap_leaves_in_progress_request_with_active_job(client, h):
    """Activity reference = the LATER of row and job: an in_progress request
    whose producing job is still moving is not stale — even if the row is old."""
    _, _job_id = _setup(client, h)
    req_id, prod_job = _request(client, h)

    # the agent claimed it (requested → in_progress), then the ROW aged — but
    # the producing job's updated_at stays fresh (work is still landing on it)
    with SessionLocal() as db:
        u = db.get(m.User, db.get(m.Job, prod_job).user_id)
        service.request_get(db, u, req_id)  # the claim
        db.get(m.ReportFeed, req_id).created_at = datetime.now(timezone.utc) - timedelta(hours=5)
        db.commit()

    with SessionLocal() as db:
        n = service.reap_stalled_requests(db, max_stale_seconds=3600)
    assert n == 0
    assert _feed_state(req_id) == "in_progress"


def test_reap_stalls_stale_in_progress_request(client, h):
    """A request the agent CLAIMED but never finished: row AND job stale →
    stalled, and the open producing job is failed too."""
    _, _job_id = _setup(client, h)
    req_id, prod_job = _request(client, h)

    with SessionLocal() as db:
        u = db.get(m.User, db.get(m.Job, prod_job).user_id)
        service.request_get(db, u, req_id)  # claim: requested → in_progress
        db.commit()

    _backdate(req_id, prod_job, hours=5)

    with SessionLocal() as db:
        n = service.reap_stalled_requests(db, max_stale_seconds=3600)
    assert n == 1
    assert _feed_state(req_id) == "stalled"

    r = client.get(f"/api/v1/jobs/{prod_job}", headers=h)
    assert r.json()["status"] == "failed"
