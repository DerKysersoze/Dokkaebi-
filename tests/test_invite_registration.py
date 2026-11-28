"""End-to-end: invite-code user creation (docs/mockups/invite-codes/README.md).

Full flow through the REAL HTTP API (TestClient → routers → service → SQLite):

  bootstrap admin/admin (must_change_password)
    → login 403 (no token issued)
    → change-password → login → admin token
    → admin mints invite (raw code shown once, ~7d expiry)
    → register with username + password + code → 201 + token
    → same code again → 400 already used        (one-time)
    → expired code → 400 expired                (7-day window)
    → revoked code → 400 invalid
    → login: wrong password 401 · valid token live → 409 (existing rule)
    → open signup disabled by default → 403

NOTE: tests are ORDER-SENSITIVE by design (the admin account transitions
admin/admin → strong password exactly once per test database). pytest runs
them in definition order.
"""

import re
import time
from datetime import datetime, timedelta, timezone

# Module state shared across the ordered tests (one test DB per pytest run).
NEW_ADMIN_PW = "Sup3r-S3cret-Pass!"
_state = {"admin_token": None, "first_invite": None, "bob": None}


def _admin_headers(client):
    """Obtain (or reuse) the admin token. Handles the fresh admin/admin state
    (change required) and the already-upgraded state, without violating the
    one-live-token rule: the raw key is captured exactly once, at first login."""
    if _state["admin_token"]:
        return {"X-Dokkaebi-Token": _state["admin_token"]}
    r = client.post("/api/v1/login", json={"username": "admin", "password": NEW_ADMIN_PW})
    if r.status_code == 401:
        r = client.post(
            "/api/v1/change-password",
            json={"username": "admin", "current_password": "admin", "new_password": NEW_ADMIN_PW},
        )
        assert r.status_code == 200, r.text
        r = client.post("/api/v1/login", json={"username": "admin", "password": NEW_ADMIN_PW})
    assert r.status_code == 200, r.text
    _state["admin_token"] = r.json()["token"]
    return {"X-Dokkaebi-Token": _state["admin_token"]}


def _uniq(prefix):
    return f"{prefix}{int(time.time() * 1000)}{time.time_ns() % 10000}"


# ---- 1 · bootstrap ----

def test_bootstrap_admin_requires_password_change(client):
    """The server bootstraps admin/admin with must_change_password: login with
    the default password 403s and issues NO token (the one-live-token rule
    must not be able to lock the admin out of first login)."""
    r = client.post("/api/v1/login", json={"username": "admin", "password": "admin"})
    assert r.status_code == 403, r.text
    assert "password change required" in r.json()["detail"]
    assert "token" not in r.json()


def test_admin_change_password_then_login(client):
    r = client.post(
        "/api/v1/change-password",
        json={"username": "admin", "current_password": "wrong-current", "new_password": NEW_ADMIN_PW},
    )
    assert r.status_code == 401, r.text
    r = client.post(
        "/api/v1/change-password",
        json={"username": "admin", "current_password": "admin", "new_password": NEW_ADMIN_PW},
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/login", json={"username": "admin", "password": NEW_ADMIN_PW})
    assert r.status_code == 200, r.text
    _state["admin_token"] = r.json()["token"]
    me = client.get("/api/v1/users/me", headers=_admin_headers(client))
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["username"] == "admin"
    assert body["is_admin"] is True
    assert body["must_change_password"] is False


# ---- 2 · invite minting (admin-gated) ----

def test_non_admin_cannot_mint_or_list_invites(client, token):
    h = {"X-Dokkaebi-Token": token}
    assert client.post("/api/v1/invites", headers=h).status_code == 403
    assert client.get("/api/v1/invites", headers=h).status_code == 403


def test_admin_mints_invite(client):
    r = client.post("/api/v1/invites", headers=_admin_headers(client))
    assert r.status_code == 201, r.text
    body = r.json()
    _state["first_invite"] = body
    # Shape: DOK- + 4 groups of 5, unambiguous uppercase/alnum (no I L O 0 1)
    assert re.fullmatch(r"DOK-[A-Z2-9]{5}(-[A-Z2-9]{5}){3}", body["code"]), body["code"]
    # Expiry ≈ 7 days from creation
    exp = datetime.fromisoformat(body["expires_at"])
    delta = exp - datetime.now(timezone.utc)
    assert timedelta(days=6, hours=23) < delta < timedelta(days=8)
    assert body["id"]


# ---- 3 · registration (the combo) ----

def test_register_with_username_password_invite_code(client):
    inv = _state["first_invite"]
    bob = _uniq("bob")
    r = client.post(
        "/api/v1/register",
        json={"username": bob, "password": "Correct-Horse-99", "invite_code": inv["code"]},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["username"] == bob
    assert body["token"].startswith("dkb_")
    _state["bob"] = bob
    # The new token works immediately on a protected route
    me = client.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": body["token"]})
    assert me.status_code == 200, me.text
    assert me.json()["username"] == bob
    assert me.json()["is_admin"] is False


def test_invite_code_is_one_time(client):
    """The SAME code must be rejected after first use (core requirement)."""
    inv = _state["first_invite"]
    r = client.post(
        "/api/v1/register",
        json={"username": _uniq("carol"), "password": "Second-User-777", "invite_code": inv["code"]},
    )
    assert r.status_code == 400, r.text
    assert "already used" in r.json()["detail"]
    # ...and the admin list marks it used, attributed to bob
    rows = client.get("/api/v1/invites", headers=_admin_headers(client)).json()["invites"]
    row = next(x for x in rows if x["id"] == inv["id"])
    assert row["status"] == "used"
    assert row["used_by"] == _state["bob"]
    assert "code" not in row  # raw codes are never returned after minting


def test_invite_code_expiry_blocks_registration(client):
    """A code past its 7-day window must be rejected (time-shifted in DB)."""
    r = client.post("/api/v1/invites", headers=_admin_headers(client))
    assert r.status_code == 201
    inv = r.json()
    from core import models as m
    from core.db import SessionLocal

    with SessionLocal() as db:
        row = db.get(m.InviteCode, inv["id"])
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    r2 = client.post(
        "/api/v1/register",
        json={"username": _uniq("expired"), "password": "Expired-Code-99", "invite_code": inv["code"]},
    )
    assert r2.status_code == 400, r2.text
    assert "expired" in r2.json()["detail"]
    # A failed expiry check must not consume the code (row stays unused)
    with SessionLocal() as db:
        assert db.get(m.InviteCode, inv["id"]).used_at is None


def test_admin_can_revoke_unused_code(client):
    r = client.post("/api/v1/invites", headers=_admin_headers(client))
    assert r.status_code == 201
    inv = r.json()
    r2 = client.delete(f"/api/v1/invites/{inv['id']}", headers=_admin_headers(client))
    assert r2.status_code == 200, r2.text
    r3 = client.post(
        "/api/v1/register",
        json={"username": _uniq("revoked"), "password": "Revoked-Code-88", "invite_code": inv["code"]},
    )
    assert r3.status_code == 400, r3.text
    assert "invalid" in r3.json()["detail"]


def test_admin_cannot_revoke_used_code(client):
    inv = _state["first_invite"]
    r = client.delete(f"/api/v1/invites/{inv['id']}", headers=_admin_headers(client))
    assert r.status_code == 409, r.text  # audit row must stay


def test_failed_registration_does_not_consume_code(client):
    """Username conflict (409) is checked BEFORE the claim — the code must
    remain usable by the rightful new username."""
    r = client.post("/api/v1/invites", headers=_admin_headers(client))
    assert r.status_code == 201
    inv = r.json()
    r2 = client.post(
        "/api/v1/register",
        json={"username": _state["bob"], "password": "Taken-Name-42", "invite_code": inv["code"]},
    )
    assert r2.status_code == 409, r2.text  # bob's username is taken
    r3 = client.post(
        "/api/v1/register",
        json={"username": _uniq("dave"), "password": "Code-Still-Valid-1", "invite_code": inv["code"]},
    )
    assert r3.status_code == 201, r3.text  # the code survived the failed attempt


# ---- 4 · login rules ----

def test_login_rejects_wrong_password(client):
    r = client.post(
        "/api/v1/login", json={"username": _state["bob"], "password": "Wrong-Pass-123"}
    )
    assert r.status_code == 401, r.text
    # Unknown user → same uniform 401 (no enumeration)
    r = client.post(
        "/api/v1/login", json={"username": _uniq("ghost"), "password": "Wrong-Pass-123"}
    )
    assert r.status_code == 401
    assert r.json()["detail"] == client.post(
        "/api/v1/login", json={"username": _state["bob"], "password": "Also-Wrong-9"}
    ).json()["detail"]


def test_login_409_while_valid_token_exists(client):
    """Existing one-live-token rule: bob already holds a live token from
    registration, so a second login 409s (use the stored key or rotate)."""
    r = client.post(
        "/api/v1/login", json={"username": _state["bob"], "password": "Correct-Horse-99"}
    )
    assert r.status_code == 409, r.text


# ---- 5 · open signup + misc ----

def test_open_signup_disabled_by_default(client, monkeypatch):
    """The legacy passwordless endpoint is OFF by default now that invite-code
    auth exists (conftest pins it ON for the legacy token-fixture flows; this
    test proves the 403 gate when the flag is off)."""
    from core.config import settings

    monkeypatch.setattr(settings, "allow_open_signup", False)
    r = client.post("/api/v1/users", json={"username": _uniq("open")})
    assert r.status_code == 403, r.text
    assert "open signup is disabled" in r.json()["detail"]


def test_change_password_unknown_user_404(client):
    r = client.post(
        "/api/v1/change-password",
        json={"username": _uniq("ghost"), "current_password": "whatever", "new_password": "New-Pass-12345"},
    )
    assert r.status_code == 404, r.text


def test_register_short_password_rejected(client):
    r = client.post("/api/v1/invites", headers=_admin_headers(client))
    assert r.status_code == 201
    inv = r.json()
    r2 = client.post(
        "/api/v1/register",
        json={"username": _uniq("shortpw"), "password": "short", "invite_code": inv["code"]},
    )
    assert r2.status_code == 422, r2.text  # schema enforces min_length=8


# ---- 6 · bootstrap regression: legacy deployments ----

def test_bootstrap_adopts_legacy_passwordless_admin(client):
    """REGRESSION (real-dev-DB incident 2026-11-28): a deployment where
    `admin` ALREADY existed as a legacy token-only account (open signup before
    invite auth; passwordless → can never password-login, not an admin) must be
    ADOPTED at server start: default password + is_admin + must_change_password
    + its live token purged (else the 409 rule locks out first login).
    Run LAST: it resets the admin account state after the earlier tests."""
    from sqlalchemy import select

    from core import models as m
    from core.db import SessionLocal
    from server.main import app as _app
    from fastapi.testclient import TestClient

    # 1) degrade admin to the legacy state (passwordless, non-admin, live token from earlier tests)
    with SessionLocal() as db:
        u = db.scalar(select(m.User).where(m.User.username == "admin"))
        assert u is not None
        assert u.password_hash  # earlier tests set a real password
        u.password_hash = None
        u.is_admin = False
        u.must_change_password = False
        db.commit()

    # 2) "restart" the app — lifespan runs bootstrap again and must adopt the account
    with TestClient(_app) as c2:
        with SessionLocal() as db:
            u = db.scalar(select(m.User).where(m.User.username == "admin"))
            assert u.password_hash  # adopted: default password set
            assert u.is_admin is True
            assert u.must_change_password is True
            # live token purged at adoption → first login cannot 409
            from core import auth_users as au
            assert au._live_user_token(db, u.id) is None

        r = c2.post("/api/v1/login", json={"username": "admin", "password": "admin"})
        assert r.status_code == 403 and "password change required" in r.json()["detail"]
        r = c2.post(
            "/api/v1/change-password",
            json={"username": "admin", "current_password": "admin", "new_password": "Adopted-Pass-99!"},
        )
        assert r.status_code == 200, r.text
        r = c2.post("/api/v1/login", json={"username": "admin", "password": "Adopted-Pass-99!"})
        assert r.status_code == 200, r.text  # would 409 if the legacy token had survived
        tok = r.json()["token"]
        me = c2.get("/api/v1/users/me", headers={"X-Dokkaebi-Token": tok})
        assert me.status_code == 200 and me.json()["is_admin"] is True
