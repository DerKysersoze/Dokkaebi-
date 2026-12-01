"""On-behalf token revocation + audit (docs/auth-redesign-plan.md §4.4).

The full HTTP contract of `DELETE /api/v1/admin/users/{user_id}/tokens/{token_id}`
and its audit reader `GET /api/v1/admin/users/{user_id}/token-revocations`:

  - admin-gated: a non-admin 403s even with a valid reason;
  - reason REQUIRED (the audit contract): missing → 422, blank → 400;
  - uniform 404 for an unknown target / unknown token / a token of another
    workspace (no enumeration);
  - the token row is hard-deleted (the credential dies immediately) while the
    durable record is the `token_revocations` audit row — who/which/why/
    via_view_as — written in the same transaction;
  - the VIEW-AS CARVE-OUT (the single writable route inside a read-only
    session): it works for the workspace being viewed (via_view_as=True,
    attributed to the minting admin) and 404s for any other target — while
    every other mutation in the view-as session 403s;
  - the raw token value NEVER appears in any response (mint, list, revoke,
    audit);
  - audit read matrix: admin (any target) · owner (own workspace) · view-as
    (own workspace) · outsider 403 · unknown target 404.

Conventions follow tests/test_admin_users.py: own admin (open signup +
test-side is_admin flip), never the bootstrap `admin` account, one test DB
per pytest run. Tests are order-sensitive within this file (shared state).
"""

import time
import uuid

import pytest
from sqlalchemy import select

from core import models as m
from core import service
from core.common import hash_key
from core.db import SessionLocal

# Module state shared across the ordered tests (one test DB per pytest run).
_st = {
    "admin_tok": None, "admin_uid": None, "admin_name": None,
    "tgt_tok": None, "tgt_uid": None, "tgt_name": None,
    "other_tok": None, "other_uid": None, "other_name": None,
    "other_raw": None,  # 'other's live mcp token (the cross-workspace 404 target)
}


def _uniq(prefix):
    return f"{prefix}{int(time.time() * 1000)}{time.time_ns() % 10000}"


def _signup(client, prefix):
    uname = _uniq(prefix)
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["token"], body["user_id"], uname


def _grant_admin(client, user_id):
    """Test-side admin grant (no API grants admin — chicken and egg)."""
    with SessionLocal() as db:
        u = db.get(m.User, user_id)
        assert u is not None
        u.is_admin = True
        db.commit()


def _ctx(client):
    """Idempotent setup: own admin + target + a third workspace."""
    if not _st["admin_tok"]:
        tok, uid, uname = _signup(client, "revadm")
        _grant_admin(client, uid)
        _st["admin_tok"], _st["admin_uid"], _st["admin_name"] = tok, uid, uname
    if not _st["tgt_tok"]:
        tok, uid, uname = _signup(client, "revtgt")
        _st["tgt_tok"], _st["tgt_uid"], _st["tgt_name"] = tok, uid, uname
    if not _st["other_tok"]:
        tok, uid, uname = _signup(client, "revoth")
        _st["other_tok"], _st["other_uid"], _st["other_name"] = tok, uid, uname
    return _st


def _ah(tok):
    return {"X-Dokkaebi-Token": tok}


def _row_id(raw):
    with SessionLocal() as db:
        row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(raw)))
        assert row is not None
        return row.id


def _audit(client, headers, user_id):
    return client.get(f"/api/v1/admin/users/{user_id}/token-revocations", headers=headers)


def _assert_dead(raw):
    with pytest.raises(service.ServiceError) as ei:
        with SessionLocal() as db:
            service.authenticate(db, raw)
    assert ei.value.status == 401


# ---- 1 · gate + reason contract (no token is touched here) ----

def test_gate_and_reason_contract(client):
    s = _ctx(client)
    unknown_user, unknown_tok = str(uuid.uuid4()), str(uuid.uuid4())

    # non-admin: 403 even with a perfectly good reason (the gate runs first)
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{unknown_tok}",
        headers=_ah(s["tgt_tok"]), json={"reason": "legit-sounding"},
    )
    assert r.status_code == 403, r.text
    assert "admin role required" in r.json()["detail"]

    # missing reason: 422 (the audit contract — `reason` is a required field)
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{unknown_tok}",
        headers=_ah(s["admin_tok"]),
    )
    assert r.status_code == 422, r.text

    # blank reason: the field is present but empty → the service strips it → 400
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{unknown_tok}",
        headers=_ah(s["admin_tok"]), json={"reason": "   "},
    )
    assert r.status_code == 400, r.text
    assert "reason is required" in r.json()["detail"]


# ---- 2 · direct admin revocation + the durable audit row ----

def test_direct_admin_revoke_audit_fields(client):
    s = _ctx(client)
    # the target mints an MCP token (raw shown exactly once)
    r = client.post("/api/v1/mcp-tokens", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 201, r.text
    raw = r.json()["token"]
    tid = _row_id(raw)

    # direct admin revokes on behalf — reason required, audit-logged
    reason = "token leaked in a screenshot — security review"
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{tid}",
        headers=_ah(s["admin_tok"]), json={"reason": reason},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "revoked": True,
        "token_id": tid,
        "reason": reason,
        "via_view_as": False,
        "revoked_by": s["admin_uid"],
    }
    assert raw not in r.text  # the raw key never comes back

    # the credential is dead …
    _assert_dead(raw)
    # … but the target's session token survives (no cascade anywhere)
    assert client.get("/api/v1/users/me", headers=_ah(s["tgt_tok"])).status_code == 200

    # the durable audit row — every field, metadata only
    r = _audit(client, _ah(s["admin_tok"]), s["tgt_uid"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == s["tgt_name"]
    rows = body["revocations"]
    assert rows, "expected an audit row"
    row = rows[0]
    assert set(row) == {
        "id", "token_id", "username", "token_type", "revoked_by",
        "revoked_by_username", "reason", "via_view_as", "revoked_at",
    }
    assert row["token_id"] == tid
    assert row["username"] == s["tgt_name"]       # username snapshot
    assert row["token_type"] == "mcp"
    assert row["reason"] == reason
    assert row["via_view_as"] is False
    assert row["revoked_by"] == s["admin_uid"]
    assert row["revoked_by_username"] == s["admin_name"]
    assert row["revoked_at"]
    assert raw not in r.text


# ---- 3 · uniform 404s (no enumeration) ----

def test_wrong_targets_and_tokens_404(client):
    s = _ctx(client)
    # unknown target
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{uuid.uuid4()}/tokens/{uuid.uuid4()}",
        headers=_ah(s["admin_tok"]), json={"reason": "x"},
    )
    assert r.status_code == 404, r.text

    # known target, unknown token
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{uuid.uuid4()}",
        headers=_ah(s["admin_tok"]), json={"reason": "x"},
    )
    assert r.status_code == 404, r.text

    # a token that belongs to ANOTHER workspace: uniform 404 (same as unknown)
    r = client.post("/api/v1/mcp-tokens", headers=_ah(s["other_tok"]))
    assert r.status_code == 201, r.text
    _st["other_raw"] = r.json()["token"]
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{_row_id(_st['other_raw'])}",
        headers=_ah(s["admin_tok"]), json={"reason": "x"},
    )
    assert r.status_code == 404, r.text
    # …and the foreign token is untouched (still live on its own surface)
    with SessionLocal() as db:
        assert service.authenticate(db, _st["other_raw"]).kind == "mcp"


# ---- 4 · the view-as carve-out (the single writable route in a read-only session) ----

def test_viewas_carve_out_full_flow(client):
    s = _ctx(client)
    # mint the view-as session (raw once, 2 h TTL)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201, r.text
    va = r.json()["token"]
    v = _ah(va)

    # scoped to the target; the banner identity is the minting admin
    me = client.get("/api/v1/users/me", headers=v)
    assert me.status_code == 200, me.text
    assert me.json()["username"] == s["tgt_name"]
    assert me.json()["viewing_as"] == {"viewer_username": s["admin_name"]}

    # every OTHER mutation in the view-as session is refused
    assert client.put("/api/v1/settings", json={"board_default_filter": "all"}, headers=v).status_code == 403
    assert client.post("/api/v1/agents", json={"name": "nope", "provider": "custom"}, headers=v).status_code == 403

    # the target mints a fresh MCP token (the admin's revocation target)
    r = client.post("/api/v1/mcp-tokens", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 201, r.text
    raw = r.json()["token"]

    # the admin SEES the target's tokens via the (scoped) list — metadata only
    r = client.get("/api/v1/mcp-tokens", headers=v)
    assert r.status_code == 200, r.text
    rows = r.json()["tokens"]
    assert len(rows) == 1
    tid = rows[0]["id"]
    assert raw not in r.text

    # …and revokes it on behalf — the carve-out, attributed to the minting admin
    reason = "abuse reported by another workspace"
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{tid}",
        headers=v, json={"reason": reason},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["revoked"] is True and body["token_id"] == tid
    assert body["reason"] == reason
    assert body["via_view_as"] is True
    assert body["revoked_by"] == s["admin_uid"]
    assert raw not in r.text

    # the credential is dead
    _assert_dead(raw)

    # the revoker reads back the audit entry (via_view_as + the admin's name).
    # Match by token_id — `revoked_at` is second-precision (SQLite) and the
    # rows' uuid ids are random, so "newest first" is not a stable pick here
    # (the same flake class test_admin_users._force_expire_otp documents).
    r = _audit(client, v, s["tgt_uid"])
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["revocations"] if x["token_id"] == tid)
    assert row["via_view_as"] is True
    assert row["revoked_by"] == s["admin_uid"]
    assert row["revoked_by_username"] == s["admin_name"]
    assert row["reason"] == reason
    assert row["token_type"] == "mcp"


# ---- 5 · view-as cannot reach another workspace (uniform 404) ----

def test_viewas_cannot_target_other_workspace(client):
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201, r.text
    v = _ah(r.json()["token"])

    # 'other' has a live mcp token (from test 3) — the view-as session of the
    # TARGET cannot touch it: uniform 404, identical to an unknown target.
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['other_uid']}/tokens/{_row_id(s['other_raw'])}",
        headers=v, json={"reason": "nope"},
    )
    assert r.status_code == 404, r.text
    # the foreign token survives
    with SessionLocal() as db:
        assert service.authenticate(db, s["other_raw"]).kind == "mcp"
    # and no audit row was written against 'other'
    r = _audit(client, _ah(s["other_tok"]), s["other_uid"])
    assert r.status_code == 200
    assert r.json()["revocations"] == []


# ---- 6 · audit read matrix ----

def test_audit_read_matrix(client):
    s = _ctx(client)
    # audit rows exist on the target (tests 2 + 4)
    r = _audit(client, _ah(s["admin_tok"]), s["tgt_uid"])
    assert r.status_code == 200, r.text
    assert len(r.json()["revocations"]) == 2

    # owner: own workspace
    r = _audit(client, _ah(s["tgt_tok"]), s["tgt_uid"])
    assert r.status_code == 200, r.text
    assert len(r.json()["revocations"]) == 2

    # outsider: someone else's workspace → 403
    r = _audit(client, _ah(s["other_tok"]), s["tgt_uid"])
    assert r.status_code == 403, r.text

    # outsider: own (empty) workspace is fine
    r = _audit(client, _ah(s["other_tok"]), s["other_uid"])
    assert r.status_code == 200, r.text
    assert r.json()["revocations"] == []

    # unknown target → 404 (even for an admin)
    r = _audit(client, _ah(s["admin_tok"]), str(uuid.uuid4()))
    assert r.status_code == 404, r.text


# ---- 7 · session tokens are revocable on behalf too (LAST — kills the target's session) ----

def test_session_token_also_revocable(client):
    s = _ctx(client)
    tid = _row_id(s["tgt_tok"])
    r = client.request(
        "DELETE", f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{tid}",
        headers=_ah(s["admin_tok"]), json={"reason": "compromised session token"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["via_view_as"] is False
    # the session dies; the audit says token_type "user" (matched by token_id —
    # `revoked_at` is second-precision, so "newest first" is not a stable pick)
    assert client.get("/api/v1/users/me", headers=_ah(s["tgt_tok"])).status_code == 401
    r = _audit(client, _ah(s["admin_tok"]), s["tgt_uid"])
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["revocations"] if x["token_id"] == tid)
    assert row["token_type"] == "user"
    assert row["reason"] == "compromised session token"
