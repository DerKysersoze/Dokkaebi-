# Skill/MD serving (docs/skill-serving-plan.md) — the server-served protocol
# document + the Compliance-contract hard rules:
#   * seed file served with provenance (version from frontmatter, source=file)
#   * admin saves append-only revisions (DB becomes source of truth; live on
#     the next read — no restart)
#   * reset re-adopts the seed as a NEW revision (history kept)
#   * REST: readable by every workspace, writes admin tier, history admin tier
#   * hard rules: malformed unique-ID 422 on job_create; zero-work job_complete
#     409 on the agent channel (manual=False) with the no_log + human-override
#     escape hatches; job_fail exempt.
import time

from core import models as m
from core import schemas as s
from core import service
from core.common import ServiceError
from core.db import SessionLocal

VALID_ID = "aB3Zx#K9pQ2mL4vT"


def _user_id(client, h):
    r = client.get("/api/v1/users/me", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["user_id"]


def _promote_admin(client, h):
    uid = _user_id(client, h)
    with SessionLocal() as db:
        u = db.get(m.User, uid)
        u.is_admin = True
        db.commit()


def _agent(client, h):
    r = client.post("/api/v1/agents", json={"name": f"skill-{int(time.time() * 1000)}", "provider": "custom"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _job(client, h, agent, **kw):
    body = {"agent_id": agent, "task": "skill-serving test", **kw}
    r = client.post("/api/v1/jobs", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- serving surface

def test_seed_served_with_provenance(client, h):
    with SessionLocal() as db:
        v = service.get_skill_md(db)
    # shape — every consumer (MCP tool, resource, REST, admin UI) reads these
    assert set(v) >= {"version", "revision", "updated", "updated_by", "action", "size", "content", "source"}
    # content — the canonical protocol, including the new enforcement section
    assert "Dokkaebi Reporting" in v["content"]
    assert "Compliance contract" in v["content"]
    assert "get_skill_md" in v["content"]
    # the frontmatter version is parsed out for the version resource
    assert v["version"] == "1.0.0"
    # no admin revision saved yet in a fresh table → the seed file is the source
    with SessionLocal() as db2:
        from sqlalchemy import func, select
        latest = db2.scalar(select(func.max(m.SkillRuleRevision.version)))
    if latest is None:
        assert v["source"] == "file"
        assert v["revision"] == 0


def test_admin_save_appends_revision_and_becomes_source(client, h):
    _promote_admin(client, h)
    custom = "---\nversion: 9.9.9\nupdated: 2026-11-30\n---\n\n# Dokkaebi Reporting\n\nCustom rule for this test run.\n"
    r = client.put("/api/v1/admin/skill-rules", json={"content_md": custom}, headers=h)
    assert r.status_code == 200, r.text
    v1 = r.json()
    assert v1["version"] == "9.9.9"
    assert v1["action"] in ("created", "updated", "reset")
    assert v1["updated_by"]  # attributed
    with SessionLocal() as db:
        v = service.get_skill_md(db)
    assert v["source"] == "db"  # DB now wins over the seed file
    assert "# Dokkaebi Reporting" in v["content"]


def test_second_save_increments_revision(client, h):
    _promote_admin(client, h)
    r = client.put("/api/v1/admin/skill-rules", json={"content_md": "---\nversion: 9.9.10\n---\n\n# Dokkaebi Reporting\n\nAnother revision."}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["action"] == "updated"
    with SessionLocal() as db:
        v = service.get_skill_md(db)
    assert v["version"] == "9.9.10"


def test_reset_re_adopts_seed_as_new_revision(client, h):
    _promote_admin(client, h)
    r = client.post("/api/v1/admin/skill-rules/reset", headers=h)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["action"] == "reset"
    assert "Compliance contract" in v["content"]  # the real seed came back
    with SessionLocal() as db:
        v2 = service.get_skill_md(db)
    assert v2["content"] == v["content"]
    # history kept the earlier revisions (append-only)
    hist = service.list_revisions(db)
    assert len(hist) >= 3
    assert {row["action"] for row in hist} >= {"created", "updated", "reset"}


def test_save_rejects_tiny_and_oversized(client, h):
    _promote_admin(client, h)
    r = client.put("/api/v1/admin/skill-rules", json={"content_md": "too small"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.put("/api/v1/admin/skill-rules", json={"content_md": "# big\n" + "x" * (33_000)}, headers=h)
    assert r.status_code == 413, r.text


def test_rest_get_readable_by_any_workspace(client, h):
    r = client.get("/api/v1/admin/skill-rules", headers=h)
    assert r.status_code == 200, r.text
    assert "content" in r.json()


def test_rest_put_forbidden_for_non_admin(client, h):
    r = client.put("/api/v1/admin/skill-rules", json={"content_md": "# nope\n" + "x" * 60}, headers=h)
    assert r.status_code == 403, r.text


def test_rest_history_requires_admin(client, h):
    assert client.get("/api/v1/admin/skill-rules/history", headers=h).status_code == 403
    _promote_admin(client, h)
    r = client.get("/api/v1/admin/skill-rules/history?limit=10", headers=h)
    assert r.status_code == 200, r.text
    assert isinstance(r.json()["history"], list) and r.json()["history"]


# ---------------------------------------------------------------- hard rules (Compliance contract)

def test_create_job_rejects_malformed_unique_id_meta(client, h):
    agent = _agent(client, h)
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t", "meta": {"unique_id": "bad-id"}}, headers=h)
    assert r.status_code == 422, r.text
    assert "aB3Zx#K9pQ2mL4vT" in r.text or "5 alphanumerics" in r.text  # the corrective hint


def test_create_job_rejects_malformed_session_tag(client, h):
    agent = _agent(client, h)
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t", "tags": ["dokkaebi-session:nope"]}, headers=h)
    assert r.status_code == 422, r.text


def test_create_job_accepts_valid_unique_id(client, h):
    agent = _agent(client, h)
    r = client.post(
        "/api/v1/jobs",
        json={"agent_id": agent, "task": "t", "tags": [f"dokkaebi-session:{VALID_ID}"], "meta": {"unique_id": VALID_ID}},
        headers=h,
    )
    assert r.status_code == 201, r.text


def _complete(db, user, job_id, *, manual):
    return service.complete_job(db, user, s.JobClose(job_id=job_id, summary_note="test"), manual=manual)


def test_agent_channel_complete_blocked_when_zero_work_logged(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent)
    uid = _user_id(client, h)
    with SessionLocal() as db:
        user = db.get(m.User, uid)
        try:
            _complete(db, user, job["id"], manual=False)
            raise AssertionError("expected ServiceError(409)")
        except ServiceError as e:
            assert e.status == 409
            assert "no work logged" in e.message
            assert "no_log" in e.message  # the escape hatch is in the hint
        # human override (Close-job card) is NOT blocked
        job = _complete(db, user, job["id"], manual=True)
        assert job.status == "completed"


def test_no_log_escape_hatch(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent, meta={"no_log": True})
    uid = _user_id(client, h)
    with SessionLocal() as db:
        user = db.get(m.User, uid)
        job = _complete(db, user, job["id"], manual=False)  # declared up front → allowed
        assert job.status == "completed"


def test_work_logged_job_completes(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent)
    r = client.post(f"/api/v1/jobs/{job['id']}/events", json={"job_id": job["id"], "type": "progress", "text": "did the work"}, headers=h)
    assert r.status_code == 200, r.text
    uid = _user_id(client, h)
    with SessionLocal() as db:
        user = db.get(m.User, uid)
        job = _complete(db, user, job["id"], manual=False)
        assert job.status == "completed"


def test_job_fail_exempt_from_zero_work_rule(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent)
    uid = _user_id(client, h)
    with SessionLocal() as db:
        user = db.get(m.User, uid)
        job = service.fail_job(db, user, s.JobFail(job_id=job["id"], reason="blew up before logging"), manual=False)
        assert job.status == "failed"
