# P3 — rename project (docs/ui-qol-plan.md item 1, approved 2026-11-25).
# PATCH /api/v1/projects/{name} {"name": "..."} — rename with cascade + audit.
#
# Semantics (plan §1 + build handoff decisions, both user-approved):
#   * Single transaction: projects.name → jobs.project (string assignment key)
#     → other projects' merged_into lineage. JobLink / ProjectMember /
#     ProjectSummary use project_id FKs — unaffected (handoff cascade correction).
#   * Audit: append {from, to, renamed_by, renamed_at} to rename_history
#     (goal_history pattern — old names kept as a log).
#   * 409 if the name is taken (exact match — same rule as create) or is the
#     reserved 'unsorted' (any case); 400 for a blank name.
#   * 404 unknown name (lookup is not owner-scoped); 403 if the renamer is
#     neither owner nor member of that project.
#   * No-op: new == current name → 200, no history row.

import time

import core.models as m  # noqa: E402
from core.db import SessionLocal  # noqa: E402


def _user(client, username):
    r = client.post("/api/v1/users", json={"username": username})
    assert r.status_code == 201, r.text
    return {"X-Dokkaebi-Token": r.json()["token"]}


def _agent(client, h, name="r-agent"):
    r = client.post("/api/v1/agents", json={"name": name, "provider": "custom"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _job(client, h, agent, task="t", **kw):
    r = client.post("/api/v1/jobs", json={"agent_id": agent, "task": task, **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _proj(client, h, name, kind="project", goal="the endstate"):
    body = {"name": name, "kind": kind}
    if kind == "project":
        body["goal"] = goal
    r = client.post("/api/v1/projects", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _detail(client, h, name):
    r = client.get(f"/api/v1/projects/{name}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- happy path

def test_rename_cascades_jobs_and_writes_audit(client, h):
    owner = client.get("/api/v1/users/me", headers=h).json()["username"]
    _proj(client, h, "Reno Src")
    agent = _agent(client, h)
    j = _job(client, h, agent, project="Reno Src")

    r = client.patch("/api/v1/projects/Reno Src", json={"name": "Reno Dst"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Reno Dst"

    # the job's assignment key followed
    rows = client.get("/api/v1/jobs", headers=h).json()["jobs"]
    row = [x for x in rows if x["id"] == j["id"]][0]
    assert row["project"] == "Reno Dst"

    # old name is gone, new name resolves, goal preserved
    assert client.get("/api/v1/projects/Reno Src", headers=h).status_code == 404
    d = _detail(client, h, "Reno Dst")
    assert d["goal"] == "the endstate"

    # audit row (goal_history pattern)
    hist = d["rename_history"]
    assert len(hist) == 1
    assert hist[0]["from"] == "Reno Src" and hist[0]["to"] == "Reno Dst"
    assert hist[0]["renamed_by"] == owner and hist[0]["renamed_at"]


def test_rename_mutual_bucket_follows_too(client, h):
    """Item 1 = 'rename bubbles & mutuals' — buckets are first-class circles."""
    _proj(client, h, "Mut One", kind="mutual")
    agent = _agent(client, h, "r-agent-mut")
    j = _job(client, h, agent, project="Mut One")

    r = client.patch("/api/v1/projects/Mut One", json={"name": "Mut Two"}, headers=h)
    assert r.status_code == 200, r.text
    rows = client.get("/api/v1/jobs", headers=h).json()["jobs"]
    assert [x for x in rows if x["id"] == j["id"]][0]["project"] == "Mut Two"


def test_rename_history_accumulates_in_order(client, h):
    _proj(client, h, "Seq A")
    assert client.patch("/api/v1/projects/Seq A", json={"name": "Seq B"}, headers=h).status_code == 200
    assert client.patch("/api/v1/projects/Seq B", json={"name": "Seq C"}, headers=h).status_code == 200
    hist = _detail(client, h, "Seq C")["rename_history"]
    assert [x["from"] for x in hist] == ["Seq A", "Seq B"]
    assert [x["to"] for x in hist] == ["Seq B", "Seq C"]


# ---------------------------------------------------------------- guards

def test_rename_same_name_is_a_noop(client, h):
    _proj(client, h, "Noop Stay")
    r = client.patch("/api/v1/projects/Noop Stay", json={"name": "Noop Stay"}, headers=h)
    assert r.status_code == 200, r.text
    assert _detail(client, h, "Noop Stay")["rename_history"] == []


def test_rename_collision_409_and_exact_match(client, h):
    _proj(client, h, "Clash A")
    _proj(client, h, "Clash B")
    r = client.patch("/api/v1/projects/Clash A", json={"name": "Clash B"}, headers=h)
    assert r.status_code == 409, r.text
    # untouched, no audit row
    assert client.get("/api/v1/projects/Clash A", headers=h).status_code == 200
    assert _detail(client, h, "Clash A")["rename_history"] == []
    # exact-match rule (same as create): a case variant is a DIFFERENT name
    r = client.patch("/api/v1/projects/Clash A", json={"name": "Clash b"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/projects/Clash B", headers=h).status_code == 200


def test_rename_reserved_unsorted_rejected(client, h):
    _proj(client, h, "Reserve Me")
    for name in ("unsorted", "Unsorted"):
        r = client.patch("/api/v1/projects/Reserve Me", json={"name": name}, headers=h)
        assert r.status_code == 409, (name, r.text)
    assert client.get("/api/v1/projects/Reserve Me", headers=h).status_code == 200


def test_rename_blank_name_400(client, h):
    _proj(client, h, "Blank Guard")
    r = client.patch("/api/v1/projects/Blank Guard", json={"name": "   "}, headers=h)
    assert r.status_code == 400, r.text
    assert client.get("/api/v1/projects/Blank Guard", headers=h).status_code == 200


# ---------------------------------------------------------------- access

def test_rename_requires_owner_or_member(client, h):
    _proj(client, h, "Shared Reno")
    stranger = "stranger" + str(int(time.time() * 1000) % 10**6)
    sh = _user(client, stranger)

    # unknown name → 404 (not 403 — the lookup is not owner-scoped)
    assert client.patch("/api/v1/projects/No Such Circle", json={"name": "X"}, headers=h).status_code == 404
    assert client.patch("/api/v1/projects/No Such Circle", json={"name": "X"}, headers=sh).status_code == 404

    # a stranger who is NOT a member → 403
    r = client.patch("/api/v1/projects/Shared Reno", json={"name": "Intruder"}, headers=sh)
    assert r.status_code == 403, r.text
    assert client.get("/api/v1/projects/Shared Reno", headers=h).status_code == 200  # untouched

    # owner shares with the stranger → a member MAY rename (plan §1: owner/member)
    r = client.post("/api/v1/projects/Shared Reno/members", json={"username": stranger}, headers=h)
    assert r.status_code == 201, r.text
    r = client.patch("/api/v1/projects/Shared Reno", json={"name": "Shared Renamed"}, headers=sh)
    assert r.status_code == 200, r.text
    d = _detail(client, h, "Shared Renamed")
    assert d["rename_history"][0]["renamed_by"] == stranger


# ---------------------------------------------------------------- lineage

def test_rename_cascades_merged_into_lineage(client, h):
    _proj(client, h, "Lineage Src")
    _proj(client, h, "Lineage Tgt")
    r = client.post("/api/v1/projects/Lineage Src/archive", json={"merged_into": "Lineage Tgt"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/projects/Lineage Src", headers=h).json()["merged_into"] == "Lineage Tgt"

    r = client.patch("/api/v1/projects/Lineage Tgt", json={"name": "Lineage Tgt2"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/projects/Lineage Src", headers=h).json()["merged_into"] == "Lineage Tgt2"
