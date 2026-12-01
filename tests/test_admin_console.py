# Admin console (docs/mockups/admin-area/README.md) — P0 + P1:
#   Connections live in /admin (sessions leave the rail), hide is soft,
#   two-tier settings (You vs Deployment, 403-gated writes).
#
# Tokens (2026-11-29, docs/auth-redesign-plan.md): the old /api/v1/tokens
# surface is DELETED outright (404, no aliases — Q6); MCP tokens live on
# /api/v1/mcp-tokens (non-expiring, coexisting, no self-lockout) and are
# MCP-surface-only (REST 403 — Q5 hardening). The TTL settings are gone;
# password_policy is the new deployment row.

import os

import time
from datetime import timedelta

import core.models as m  # noqa: E402
from core import settings as st  # noqa: E402
from core.db import SessionLocal  # noqa: E402
from sqlalchemy import select  # noqa: E402


def _user_id(client, h):
    r = client.get("/api/v1/users/me", headers=h)
    assert r.status_code == 200
    return r.json()["user_id"]


def _new_user(client, name="u"):
    uname = f"{name}{os.getpid()}{int(time.time() * 1000)}"
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text
    return {"X-Dokkaebi-Token": r.json()["token"]}


def _promote_admin(client, h):
    """v1 promotion path (seed script or admin PATCH) — tests flip the flag directly."""
    uid = _user_id(client, h)
    with SessionLocal() as db:
        u = db.get(m.User, uid)
        u.is_admin = True
        db.commit()


def _insert_session(user_id, client_name="lmstudio-mcp-server-session", ended=False):
    """Direct row — sessions normally arrive from the MCP server middleware."""
    with SessionLocal() as db:
        from core.service import _now

        s = m.MCPSession(
            user_id=user_id,
            client_name=client_name,
            client_version="0.9",
            transport="stdio" if not ended else "streamable-http",
        )
        if ended:
            s.ended_at = _now() - timedelta(minutes=5)
        db.add(s)
        db.commit()
        return s.id


def _deployment_rows(keys):
    """Deployment-tier settings rows (user_id NULL), by key — for assertions/cleanup."""
    out = {}
    with SessionLocal() as db:
        for k in keys:
            row = db.scalar(select(m.Setting).where(m.Setting.key == k, m.Setting.user_id.is_(None)))
            if row is not None:
                out[k] = (row.id, row.value)
    return out


def _clear_deployment(keys):
    with SessionLocal() as db:
        for k in keys:
            row = db.scalar(select(m.Setting).where(m.Setting.key == k, m.Setting.user_id.is_(None)))
            if row is not None:
                db.delete(row)
        db.commit()


# ---------------------------------------------------------------- hide (P1)

def test_hide_suppresses_strip_but_stays_in_admin_log(client, h):
    uid = _user_id(client, h)
    sid = _insert_session(uid)

    def strip():
        r = client.get("/api/v1/sessions", headers=h)
        assert r.status_code == 200
        return [s["id"] for s in r.json()["sessions"]]

    def admin_log(include_hidden: bool):
        url = "/api/v1/admin/sessions" + ("?include_hidden=true" if include_hidden else "")
        r = client.get(url, headers=h)
        assert r.status_code == 200
        return [s for s in r.json()["sessions"] if s["id"] == sid]

    assert sid in strip() and admin_log(False)[0]["hidden"] is False

    # hide it: gone from the board strip, still auditable in the console log
    r = client.patch(f"/api/v1/admin/sessions/{sid}", json={"hidden": True}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["hidden"] is True
    assert sid not in strip()
    assert admin_log(False) == []                      # suppressed by default …
    row = admin_log(True)[0]                           # … but the record remains
    assert row["hidden"] is True and row["client_name"] == "lmstudio-mcp-server-session"

    # unhiding restores it — nothing was deleted
    r = client.patch(f"/api/v1/admin/sessions/{sid}", json={"hidden": False}, headers=h)
    assert r.status_code == 200, r.text
    assert sid in strip()


def test_hide_cross_user_403_for_non_admin_ok_for_admin(client, h):
    uid = _user_id(client, h)
    sid = _insert_session(uid)

    intruder = _new_user(client, "intruder")
    r = client.patch(f"/api/v1/admin/sessions/{sid}", json={"hidden": True}, headers=intruder)
    assert r.status_code == 403

    admin = _new_user(client, "boss")
    _promote_admin(client, admin)
    r = client.patch(f"/api/v1/admin/sessions/{sid}", json={"hidden": True}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["hidden"] is True


def test_admin_sessions_state_and_client_filters(client, h):
    uid = _user_id(client, h)
    live = _insert_session(uid, client_name="lmstudio-mcp-server-session")
    ended = _insert_session(uid, client_name="claude-desktop", ended=True)

    def ids(**params):
        from urllib.parse import urlencode

        r = client.get("/api/v1/admin/sessions?" + urlencode(params), headers=h)
        assert r.status_code == 200, r.text
        return [s["id"] for s in r.json()["sessions"]]

    assert set(ids(state="live")) >= {live} and ended not in ids(state="live")
    assert set(ids(state="ended")) >= {ended} and live not in ids(state="ended")
    assert ids(client="lmstudio") == [live]            # case-insensitive substring
    r = client.get("/api/v1/admin/sessions?state=bogus", headers=h)
    assert r.status_code == 400


# ---------------------------------------------------------------- two-tier settings

def test_user_settings_get_put_and_validation(client, h):
    r = client.get("/api/v1/settings", headers=h)
    assert r.status_code == 200
    by_key = {row["key"]: row for row in r.json()["settings"]}
    for key in ("board_default_filter", "sessions_strip_limit", "digest_pref"):
        assert key in by_key and by_key[key]["source"] == "env"

    r = client.put("/api/v1/settings", json={"board_default_filter": "active", "sessions_strip_limit": 7}, headers=h)
    assert r.status_code == 200, r.text
    by_key = {row["key"]: row for row in r.json()["settings"]}
    assert by_key["board_default_filter"]["value"] == "active" and by_key["board_default_filter"]["source"] == "saved"
    assert by_key["sessions_strip_limit"]["value"] == 7

    # unknown key → 400 …
    r = client.put("/api/v1/settings", json={"not_a_setting": True}, headers=h)
    assert r.status_code == 400
    # … and a bad value → 400 (validator, not blind storage)
    r = client.put("/api/v1/settings", json={"sessions_strip_limit": "seven"}, headers=h)
    assert r.status_code == 400

    # null resets to the env default — row deleted, provenance flips back
    r = client.put("/api/v1/settings", json={"sessions_strip_limit": None}, headers=h)
    assert r.status_code == 200, r.text
    by_key = {row["key"]: row for row in r.json()["settings"]}
    assert by_key["sessions_strip_limit"]["value"] == 4 and by_key["sessions_strip_limit"]["source"] == "env"
    # unknown key with null is still rejected
    r = client.put("/api/v1/settings", json={"not_a_setting": None}, headers=h)
    assert r.status_code == 400


def test_admin_settings_read_open_write_gated(client, h):
    # every workspace may READ deployment settings (effective values + provenance)
    r = client.get("/api/v1/admin/settings", headers=h)
    assert r.status_code == 200
    by_key = {row["key"]: row for row in r.json()["settings"]}
    assert "reaper_idle_seconds" in by_key and by_key["digest_chain"]["source"] == "env"

    # non-admin writes are refused …
    r = client.put("/api/v1/admin/settings", json={"reaper_idle_seconds": 120}, headers=h)
    assert r.status_code == 403, r.text
    assert _deployment_rows(["reaper_idle_seconds"]) == {}

    # … admins may write; the change resolves live (no restart).
    admin = _new_user(client, "deployer")
    _promote_admin(client, admin)
    try:
        r = client.put("/api/v1/admin/settings", json={"reaper_idle_seconds": 120}, headers=admin)
        assert r.status_code == 200, r.text
        by_key = {row["key"]: row for row in r.json()["settings"]}
        assert by_key["reaper_idle_seconds"]["value"] == 120 and by_key["reaper_idle_seconds"]["source"] == "saved"
        with SessionLocal() as db:
            assert st.reaper_idle_seconds(db) == 120      # worker's live resolver sees it

        # validator errors surface per-key …
        r = client.put("/api/v1/admin/settings", json={"digest_chain": "openai:"}, headers=admin)
        assert r.status_code == 400, r.text
    finally:
        _clear_deployment(["reaper_idle_seconds"])


# ---------------------------------------------------------------- tokens (2026-11-29 model)

def test_mcp_tokens_surface_and_old_routes_gone(client, h):
    """Plan §4.3/§5.6 (Q5/Q6): the old /api/v1/tokens routes are GONE outright
    (404 — no aliases); MCP tokens issue/list/revoke with NO self-lockout;
    an mcp token is MCP-surface-only (REST 403); the TTL settings are removed
    and password_policy is the new deployment row."""
    # old surface: deleted outright (Q6)
    assert client.get("/api/v1/tokens", headers=h).status_code == 404
    assert client.post("/api/v1/tokens", headers=h).status_code == 404
    assert client.request("DELETE", "/api/v1/tokens/some-id", headers=h).status_code == 404

    # mcp tokens: issue — raw key shown exactly once, then un-retrievable
    r = client.post("/api/v1/mcp-tokens", headers=h)
    assert r.status_code == 201, r.text
    raw = r.json()["token"]
    assert raw.startswith("dkb_")

    # list: metadata only — the raw material is never in the response
    body = client.get("/api/v1/mcp-tokens", headers=h)
    rows = body.json()["tokens"]
    assert len(rows) == 1
    assert rows[0]["id"] and rows[0]["created_at"]
    assert raw not in body.text

    # surface hardening (Q5): the mcp token is refused on REST
    r = client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": raw})
    assert r.status_code == 403, r.text
    assert "MCP surface only" in r.json()["detail"]

    # revoke the ONLY mcp token — no self-lockout 409 (the rule is gone, plan §7)
    r = client.request("DELETE", f"/api/v1/mcp-tokens/{rows[0]['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/mcp-tokens", headers=h).json()["tokens"] == []
    # the session token is untouched — revoking an mcp row cascades nowhere
    assert client.get("/api/v1/users/me", headers=h).status_code == 200

    # settings: the TTL rows are gone; password_policy is present (default min 8, Q2)
    by_key = {row["key"]: row for row in client.get("/api/v1/admin/settings", headers=h).json()["settings"]}
    assert "token_ttl_seconds" not in by_key
    assert "tokens_never_expire" not in by_key
    assert by_key["password_policy"]["value"]["min_length"] == 8


# ---------------------------------------------------------------- digest chain (unit)

def test_digest_pref_becomes_first_hop_and_dedupes(client, h):
    uid = _user_id(client, h)
    r = client.put("/api/v1/settings", json={"digest_pref": "openai:gpt-4o-mini"}, headers=h)
    assert r.status_code == 200, r.text

    try:
        with SessionLocal() as db:
            # test env has an empty chain → the pref is hop one on its own
            assert st.digest_chain_entries(db, uid) == [("openai", "gpt-4o-mini")]
            # deployment chain fills in behind the pref …
            row = m.Setting(key="digest_chain", user_id=None, value="anthropic:claude-haiku-3-5")
            db.add(row)
            db.commit()
            assert st.digest_chain_entries(db, uid) == [
                ("openai", "gpt-4o-mini"),
                ("anthropic", "claude-haiku-3-5"),
            ]
            # … a pref that duplicates a chain entry is not repeated
            r2 = client.put("/api/v1/settings", json={"digest_pref": "anthropic:claude-haiku-3-5"}, headers=h)
            assert r2.status_code == 200
            entries = st.digest_chain_entries(db, uid)
            assert entries[0] == ("anthropic", "claude-haiku-3-5") and len(entries) == 1
    finally:
        _clear_deployment(["digest_chain"])


# ---------------------------------------------------------------- status

def test_overview_rollup_shape(client, h):
    r = client.get("/api/v1/admin/overview", headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["db_backend"] in ("sqlite", "postgres")
    for key in ("users_total", "agents", "jobs", "sessions_visible"):
        assert isinstance(data["counts"][key], int)
    assert set(data["worker_queue"]) == {"pending", "failed"}
    assert isinstance(data["api_version"], str) and isinstance(data["live_ws_clients"], int)
