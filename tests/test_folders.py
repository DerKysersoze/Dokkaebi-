# Project folders (docs/project-folders.md): container of all work.
# Jobs declare a `project` at create time; else repo fallback; else Unsorted.
# MCP connections no longer sort here — they live in the Admin console
# (docs/mockups/admin-area/README.md); the rail counts jobs only.

import core.models as m  # noqa: E402
from core.db import SessionLocal  # noqa: E402
from core.service import resolve_folder  # noqa: E402


def _user_id(client, h):
    r = client.get("/api/v1/users/me", headers=h)
    assert r.status_code == 200
    return r.json()["user_id"]


def _agent(client, h, name="f-agent"):
    r = client.post("/api/v1/agents", json={"name": name, "provider": "custom"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _job(client, h, agent, task="t", **kw):
    body = {"agent_id": agent, "task": task, **kw}
    r = client.post("/api/v1/jobs", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _insert_session(user_id, first_job_id=None, project=None):
    """Direct row — sessions normally arrive from the MCP server middleware."""
    with SessionLocal() as db:
        s = m.MCPSession(
            user_id=user_id,
            client_name="claude-desktop",
            client_version="1.0",
            transport="stdio",
            first_job_id=first_job_id,
            project=project,
        )
        db.add(s)
        db.commit()
        return s.id


def _folders(client, h):
    r = client.get("/api/v1/folders", headers=h)
    assert r.status_code == 200, r.text
    return {f["name"]: f for f in r.json()["folders"]}


# ---------------------------------------------------------------- unit: resolution

def test_resolve_folder_precedence():
    # explicit project wins over repo
    assert resolve_folder("Alpha", "acme/heartbeat") == "Alpha"
    # blank project falls through to the repo it touches
    assert resolve_folder("   ", "acme/heartbeat") == "acme/heartbeat"
    assert resolve_folder(None, "acme/heartbeat") == "acme/heartbeat"
    # nothing anywhere → Unsorted (the reserved sink)
    assert resolve_folder("", "") == "Unsorted"
    assert resolve_folder(None, None) == "Unsorted"


# ---------------------------------------------------------------- api: create + view

def test_create_with_project_shows_in_view_and_rail(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent, project="Alpha")
    assert job["project"] == "Alpha"
    assert job["folder"] == "Alpha"

    f = _folders(client, h)
    assert "Alpha" in f and f["Alpha"]["jobs"] == 1


def test_reserved_unsorted_rejected_on_create_and_move(client, h):
    agent = _agent(client, h)
    for name in ("unsorted", "Unsorted"):
        r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": "t", "project": name}, headers=h)
        assert r.status_code == 409, (name, r.text)

    job = _job(client, h, agent, repo="acme/x")
    for name in ("unsorted", "Unsorted"):
        r = client.post(f"/api/v1/jobs/{job['id']}/move", json={"project": name}, headers=h)
        assert r.status_code == 409, (name, r.text)
    # the job is untouched by the rejected moves
    r = client.get("/api/v1/jobs", headers=h)
    row = [j for j in r.json()["jobs"] if j["id"] == job["id"]][0]
    assert row["folder"] == "acme/x"


def test_repo_fallback_and_unsorted(client, h):
    agent = _agent(client, h)
    j_repo = _job(client, h, agent, task="repo fallback", repo="acme/heartbeat")
    j_none = _job(client, h, agent, task="nowhere yet")

    assert j_repo["project"] is None and j_repo["folder"] == "acme/heartbeat"
    assert j_none["project"] is None and j_none["folder"] == "Unsorted"


def test_folders_counts_and_unsorted_last(client, h):
    agent = _agent(client, h)
    _job(client, h, agent, task="a1", project="Zeta")
    _job(client, h, agent, task="a2", project="Alpha")
    _job(client, h, agent, task="a3", project="Alpha")
    _job(client, h, agent, task="loose")  # → Unsorted
    uid = _user_id(client, h)
    _insert_session(uid, first_job_id=None, project="Alpha")  # orphan sorted into Alpha

    r = client.get("/api/v1/folders", headers=h)
    names = [f["name"] for f in r.json()["folders"]]
    assert names == ["Alpha", "Zeta", "Unsorted"]  # alphabetical, Unsorted sinks to bottom

    by = _folders(client, h)
    assert by["Alpha"]["jobs"] == 2 and by["Alpha"]["active_jobs"] == 2
    # orphan connections no longer pollute the rail — Admin console's territory
    assert "orphan_sessions" not in by["Alpha"]
    assert by["Zeta"]["jobs"] == 1 and by["Zeta"]["active_jobs"] == 1
    assert by["Unsorted"]["jobs"] == 1


# ---------------------------------------------------------------- api: board filter

def test_folder_filter_including_repo_fallback(client, h):
    agent = _agent(client, h)
    j_alpha = _job(client, h, agent, task="in alpha", project="Alpha")
    j_repo = _job(client, h, agent, task="repo fallback", repo="acme/heartbeat")
    j_loose = _job(client, h, agent, task="nowhere yet")

    def ids(param):
        r = client.get(f"/api/v1/jobs?{param}", headers=h)
        assert r.status_code == 200, r.text
        return [j["id"] for j in r.json()["jobs"]]

    assert ids("folder=Alpha") == [j_alpha["id"]]
    # repo fallback resolves through the same source of truth — filter by that name
    assert ids("folder=acme%2Fheartbeat") == [j_repo["id"]]
    assert ids("folder=Unsorted") == [j_loose["id"]]
    assert ids("folder=unsorted") == [j_loose["id"]]  # case-insensitive


# ---------------------------------------------------------------- api: moves

def test_move_job_set_then_clear(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent, task="wanderer", repo="acme/x")
    assert job["folder"] == "acme/x"

    r = client.post(f"/api/v1/jobs/{job['id']}/move", json={"project": "Beta"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["project"] == "Beta" and r.json()["folder"] == "Beta"
    assert _folders(client, h)["Beta"]["jobs"] == 1

    # "" clears the assignment → back to the repo fallback
    r = client.post(f"/api/v1/jobs/{job['id']}/move", json={"project": ""}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["project"] is None and r.json()["folder"] == "acme/x"


def test_move_job_cross_user_403(client, h):
    agent = _agent(client, h)
    job = _job(client, h, agent)

    r = client.post("/api/v1/users", json={"username": f"intruder{abs(hash(job['id']))}"})
    assert r.status_code == 201
    intruder = {"X-Dokkaebi-Token": r.json()["token"]}

    r = client.post(f"/api/v1/jobs/{job['id']}/move", json={"project": "Beta"}, headers=intruder)
    assert r.status_code == 403



