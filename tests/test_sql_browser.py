# SQL browser (phpMyAdmin-style, read-only, admin-gated):
#   core/sqlbrowser.py + server/routers/sql.py + web/app/sql (frontend).
# Coverage: admin gate (403), table list, browse pagination, the
# read-only query gate (400 on anything that isn't a single SELECT).

import os
import time

import core.models as m
from core.db import SessionLocal


def _new_user(client, name="u"):
    uname = f"{name}{os.getpid()}{int(time.time() * 1000)}"
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text
    return {"X-Dokkaebi-Token": r.json()["token"]}


def _user_id(client, h):
    r = client.get("/api/v1/users/me", headers=h)
    assert r.status_code == 200
    return r.json()["user_id"]


def _promote_admin(client, h):
    uid = _user_id(client, h)
    with SessionLocal() as db:
        u = db.get(m.User, uid)
        u.is_admin = True
        db.commit()


def _seed(client, h):
    """A job + two events for the current user — browse/query need data."""
    with SessionLocal() as db:
        u = db.get(m.User, _user_id(client, h))
        a = m.Agent(user_id=u.id, name="probe-agent")
        db.add(a)
        db.flush()
        j = m.Job(user_id=u.id, agent_id=a.id, task="sql-browser seed", status="completed", progress=100)
        db.add(j)
        db.flush()
        for i, (t, txt) in enumerate([("progress", "first step"), ("artifact", "all done")]):
            db.add(m.Event(job_id=j.id, seq=i + 1, type=t, text=txt))
        db.commit()
        return j.id


# ---------------------------------------------------------------- admin gate

def test_non_admin_403_on_all_endpoints(client, h):
    assert client.get("/api/v1/sql/tables", headers=h).status_code == 403
    assert client.get("/api/v1/sql/tables/jobs", headers=h).status_code == 403
    r = client.post("/api/v1/sql/query", json={"sql": "SELECT 1"}, headers=h)
    assert r.status_code == 403


def test_admin_gate_promotion(client, h):
    before = client.get("/api/v1/sql/tables", headers=h).status_code
    _promote_admin(client, h)
    after = client.get("/api/v1/sql/tables", headers=h)
    assert before == 403 and after.status_code == 200


# ---------------------------------------------------------------- table list

def test_tables_list_shape(client, h):
    _promote_admin(client, h)
    _seed(client, h)
    r = client.get("/api/v1/sql/tables", headers=h)
    assert r.status_code == 200, r.text
    by_name = {t["name"]: t for t in r.json()["tables"]}
    for expected in ("users", "agents", "jobs", "events", "mcp_sessions", "settings", "worker_queue"):
        assert expected in by_name, f"missing table {expected}"
    assert by_name["jobs"]["rows"] >= 1
    assert by_name["events"]["rows"] >= 2
    cols = {c["name"] for c in by_name["events"]["columns"]}
    assert {"job_id", "seq", "type", "text"} <= cols
    # internal / bookkeeping tables stay out of the browser
    assert "alembic_version" not in by_name
    assert not any(n.startswith("sqlite_") for n in by_name)


# ---------------------------------------------------------------- browsing

def test_browse_pagination_and_truncation(client, h):
    _promote_admin(client, h)
    job_id = _seed(client, h)
    r = client.get("/api/v1/sql/tables/events?limit=1&offset=0", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["table"] == "events"
    assert len(d["rows"]) == 1
    assert d["total"] >= 2
    assert d["truncated"] is True
    assert d["columns"] and d["columns"][0]["name"]

    # rest of the table: everything but the first row, no more truncation
    # (the suite DB may hold other tests' rows — count against the live total)
    r2 = client.get("/api/v1/sql/tables/events?limit=500&offset=1", headers=h)
    d2 = r2.json()
    assert d2["total"] - 1 <= 500  # assumption for the arithmetic below
    assert len(d2["rows"]) == d2["total"] - 1
    assert d2["truncated"] is False
    # rows are dicts keyed by column; my seed is there
    assert {"job_id", "seq", "type", "text"} <= set(d2["rows"][0].keys())
    assert any(row["job_id"] == job_id for row in d2["rows"])


def test_browse_unknown_table_404(client, h):
    _promote_admin(client, h)
    assert client.get("/api/v1/sql/tables/nope", headers=h).status_code == 404
    # also: a real name with a traversal-ish twist must not resolve
    assert client.get("/api/v1/sql/tables/jobs%3B--", headers=h).status_code == 404


def test_browse_limit_bounds(client, h):
    _promote_admin(client, h)
    _seed(client, h)
    # out of range → API validation (422); the cap itself is usable
    assert client.get("/api/v1/sql/tables/jobs?limit=10000", headers=h).status_code == 422
    r = client.get("/api/v1/sql/tables/jobs?limit=500", headers=h)
    assert r.status_code == 200
    assert r.json()["limit"] == 500


# ---------------------------------------------------------------- query console

def test_query_simple_select(client, h):
    _promote_admin(client, h)
    r = client.post("/api/v1/sql/query", json={"sql": "SELECT 1 AS one, 'x' AS two"}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["columns"] == ["one", "two"]
    assert d["rows"][0] == {"one": 1, "two": "x"}
    assert d["rowcount"] == 1 and d["truncated"] is False
    assert d["duration_ms"] >= 0


def test_query_real_data_and_limit_cap(client, h):
    _promote_admin(client, h)
    job_id = _seed(client, h)
    # scoped to my job so other tests' rows can't change the first row
    sql = f"SELECT seq, type, text FROM events WHERE job_id = '{job_id}' ORDER BY seq"
    r = client.post("/api/v1/sql/query", json={"sql": sql, "limit": 1}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["rowcount"] == 1
    assert d["truncated"] is True  # hit the cap without a user LIMIT → more exist
    assert d["rows"][0]["type"] == "progress"


def test_query_cte_allowed_when_readonly(client, h):
    _promote_admin(client, h)
    _seed(client, h)
    sql = "WITH recent AS (SELECT job_id, seq, text FROM events) SELECT COUNT(*) AS n FROM recent"
    r = client.post("/api/v1/sql/query", json={"sql": sql}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["n"] >= 2


def test_query_readonly_gate(client, h):
    _promote_admin(client, h)
    _seed(client, h)
    bad = [
        "DROP TABLE jobs",
        "DELETE FROM events",
        "UPDATE jobs SET task = 'x'",
        "INSERT INTO events (job_id, seq, type, text) VALUES ('x', 1, 'note', 'x')",
        "SELECT 1; DROP TABLE jobs",                      # multi-statement
        "PRAGMA table_info(jobs)",                        # sqlite meta
        "ATTACH DATABASE './x.db' AS x",                  # escape hatch
        "WITH x AS (DELETE FROM events RETURNING *) SELECT * FROM x",  # modifying CTE
        "SELECT * INTO staging FROM jobs",                # Postgres SELECT INTO
        "SHOW TABLES",                                    # not a SELECT
    ]
    # empty query is rejected at the API validation layer
    assert client.post("/api/v1/sql/query", json={"sql": ""}, headers=h).status_code == 422
    for sql in bad:
        r = client.post("/api/v1/sql/query", json={"sql": sql}, headers=h)
        assert r.status_code == 400, f"should have been rejected: {sql!r} → {r.status_code}"
        detail = r.json()["detail"]
        assert ("read-only" in detail or "not allowed" in detail or
                "one statement" in detail or "only SELECT" in detail), detail

    # and nothing was actually done
    r = client.get("/api/v1/sql/tables/events", headers=h)
    assert r.status_code == 200
    assert r.json()["total"] >= 2


def test_trailing_semicolon_is_fine(client, h):
    _promote_admin(client, h)
    r = client.post("/api/v1/sql/query", json={"sql": "SELECT 1 AS one;"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["one"] == 1
