"""Deployment password policy (docs/auth-redesign-plan.md §5.4, Q2).

Default (Q2, confirmed): min length 8, NO character-class requirements —
"by default just alphanumeric that's over 8 char required". An admin sets it
via the deployment settings row `password_policy`: PARTIAL objects are
accepted (omitted keys keep their defaults), invalid values 400, `null`
resets to the default.

Enforced at password SET time — register (invite), change-password, and the
OTP reset. In every path the check runs BEFORE the one-time claim, so a
failing set never burns an invite code or an OTP. The 400 names the active
requirement. Existing passwords are never retroactively validated.

`GET /api/v1/password-policy` is PUBLIC (the login screen shows the
requirement pre-auth) and holds no secret.

ORDERING NOTE (one test DB per pytest run; files run alphabetically): this
suite mutates a DEPLOYMENT-WIDE setting, so the autouse fixture resets the
row to the default after every test — later files in the run see the
default policy again.
"""

import time

import pytest

DEFAULT_POLICY = {
    "min_length": 8,
    "require_upper": False,
    "require_digit": False,
    "require_symbol": False,
}

# Module state shared across the ordered tests (one test DB per pytest run).
_st = {
    "admin_tok": None, "admin_uid": None, "admin_name": None,
    "pw_tok": None, "pw_uid": None, "pw_name": None, "pw_pw": None,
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
    from core.db import SessionLocal
    from core import models as m

    with SessionLocal() as db:
        u = db.get(m.User, user_id)
        assert u is not None
        u.is_admin = True
        db.commit()


def _admin(client):
    if not _st["admin_tok"]:
        tok, uid, uname = _signup(client, "poladm")
        _grant_admin(client, uid)
        _st["admin_tok"], _st["admin_uid"], _st["admin_name"] = tok, uid, uname
    return _st


def _ah(tok):
    return {"X-Dokkaebi-Token": tok}


def _set_policy(client, policy):
    """PUT the deployment policy (partial objects accepted); return the saved row."""
    s = _admin(client)
    r = client.put("/api/v1/admin/settings", json={"password_policy": policy}, headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    by_key = {row["key"]: row for row in r.json()["settings"]}
    return by_key["password_policy"]


def _public_policy(client):
    r = client.get("/api/v1/password-policy")
    assert r.status_code == 200, r.text
    return r.json()["policy"]


@pytest.fixture(autouse=True)
def _restore_default_policy(client):
    """This suite mutates a deployment-wide setting — restore the default
    after every test so later files in the run see the default policy."""
    yield
    s = _admin(client)
    r = client.put("/api/v1/admin/settings", json={"password_policy": None}, headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    assert _public_policy(client) == DEFAULT_POLICY


# ---- 1 · public endpoint: default + shape (no auth, no secret) ----

def test_public_endpoint_default_and_shape(client):
    r = client.get("/api/v1/password-policy")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"policy"}
    assert body["policy"] == DEFAULT_POLICY
    assert set(body["policy"]) == {"min_length", "require_upper", "require_digit", "require_symbol"}


# ---- 2 · admin write: partial objects, validation, reset ----

def test_admin_put_partial_object_and_validation(client):
    s = _admin(client)

    # non-admin: 403 (deployment tier)
    r = client.put("/api/v1/admin/settings", json={"password_policy": {"min_length": 16}}, headers=_ah(_signup(client, "polnon")[0]))
    assert r.status_code == 403, r.text

    # PARTIAL object: omitted keys keep their defaults (the row stores the FULL object)
    row = _set_policy(client, {"min_length": 12, "require_digit": True})
    assert row["value"] == {
        "min_length": 12,
        "require_upper": False,
        "require_digit": True,
        "require_symbol": False,
    }
    assert row["source"] == "saved"
    # the public endpoint reflects the change (login-screen hint)
    assert _public_policy(client) == row["value"]

    # invalid values: 400 (the row is unchanged)
    for bad in (
        {"min_length": 4},                  # below the 8–64 band
        {"min_length": "12"},               # not an integer
        {"require_upper": "yes"},           # not a boolean
        "12",                               # not an object
    ):
        r = client.put("/api/v1/admin/settings", json={"password_policy": bad}, headers=_ah(s["admin_tok"]))
        assert r.status_code == 400, (bad, r.text)
    assert _public_policy(client) == {
        "min_length": 12, "require_upper": False, "require_digit": True, "require_symbol": False,
    }

    # null: reset to the default (the row is deleted — resolution falls back)
    r = client.put("/api/v1/admin/settings", json={"password_policy": None}, headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    by_key = {row["key"]: row for row in r.json()["settings"]}
    assert by_key["password_policy"]["value"] == DEFAULT_POLICY
    assert by_key["password_policy"]["source"] == "env"
    assert _public_policy(client) == DEFAULT_POLICY


# ---- 3 · enforcement at register (the check runs before the claim) ----

def test_enforced_at_register(client):
    s = _admin(client)
    _set_policy(client, {"min_length": 12, "require_digit": True})

    r = client.post("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201, r.text
    code, inv_id = r.json()["code"], r.json()["id"]

    # too short → 400 naming the active requirement
    r = client.post("/api/v1/register", json={"username": _uniq("pol"), "password": "abcdefghij", "invite_code": code})
    assert r.status_code == 400, r.text
    assert "at least 12 characters" in r.json()["detail"]

    # long enough but missing the digit → 400 naming the class
    r = client.post("/api/v1/register", json={"username": _uniq("pol"), "password": "abcdefghijkl", "invite_code": code})
    assert r.status_code == 400, r.text
    assert "at least one digit" in r.json()["detail"]

    # the code was NOT burned by the failed sets (the check precedes the claim)
    # — match by id: the list is deployment-wide and other tests' active codes
    # share it (one test DB per pytest run).
    r = client.get("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert r.status_code == 200
    assert any(i["id"] == inv_id for i in r.json()["invites"]), "the code must still be active"

    # compliant → 201 + a working login
    uname = _uniq("pol")
    r = client.post("/api/v1/register", json={"username": uname, "password": "abcdefghij12", "invite_code": code})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/login", json={"username": uname, "password": "abcdefghij12"})
    assert r.status_code == 200, r.text

    # the code is DISCARDED after the successful claim (not retained)
    r = client.get("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert not any(i["id"] == inv_id for i in r.json()["invites"]), "the code must be gone"


# ---- 4 · enforcement at change-password ----

def test_enforced_at_change_password(client):
    s = _admin(client)
    # create under a lax policy (so the current password can lack an uppercase)
    _set_policy(client, {"min_length": 8})
    r = client.post("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201
    uname = _uniq("polchg")
    r = client.post("/api/v1/register", json={"username": uname, "password": "compliant-123", "invite_code": r.json()["code"]})
    assert r.status_code == 201, r.text

    # raise the policy: now an uppercase letter is required
    _set_policy(client, {"min_length": 8, "require_upper": True})

    # wrong current password still 401 (unchanged) …
    r = client.post("/api/v1/change-password", json={"username": uname, "current_password": "wrong", "new_password": "Good-Upper-99"})
    assert r.status_code == 401, r.text

    # … and a new password that lacks the class → 400 naming the rule
    r = client.post("/api/v1/change-password", json={"username": uname, "current_password": "compliant-123", "new_password": "still-lower-99"})
    assert r.status_code == 400, r.text
    assert "uppercase letter" in r.json()["detail"]

    # compliant new password → 200, and the old password is dead
    r = client.post("/api/v1/change-password", json={"username": uname, "current_password": "compliant-123", "new_password": "Good-Upper-99"})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/login", json={"username": uname, "password": "compliant-123"}).status_code == 401
    assert client.post("/api/v1/login", json={"username": uname, "password": "Good-Upper-99"}).status_code == 200


# ---- 5 · enforcement at OTP reset (the check runs before the claim) ----

def test_enforced_at_otp_reset(client):
    s = _admin(client)
    _set_policy(client, {"min_length": 8})
    r = client.post("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201
    uname = _uniq("polrst")
    r = client.post("/api/v1/register", json={"username": uname, "password": "baseline-123", "invite_code": r.json()["code"]})
    assert r.status_code == 201, r.text
    uid = next(
        u["id"]
        for u in client.get("/api/v1/admin/users", headers=_ah(s["admin_tok"])).json()["users"]
        if u["username"] == uname
    )

    # raise the policy: now a symbol is required
    _set_policy(client, {"min_length": 10, "require_symbol": True})

    r = client.post(f"/api/v1/admin/users/{uid}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": False})
    assert r.status_code == 201, r.text
    otp = r.json()["otp"]

    # new password without a symbol → 400 naming the rule …
    r = client.post("/api/v1/reset-password", json={"username": uname, "otp": otp, "new_password": "nosymbols123"})
    assert r.status_code == 400, r.text
    assert "at least one symbol" in r.json()["detail"]

    # … and the OTP was NOT burned (the check precedes the claim)
    r = client.post("/api/v1/reset-password", json={"username": uname, "otp": otp, "new_password": "S3cure-Pass!"})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/login", json={"username": uname, "password": "S3cure-Pass!"}).status_code == 200


# ---- 6 · never retroactive: a pre-existing password keeps working ----

def test_policy_change_never_retroractive(client):
    _set_policy(client, {"min_length": 8})
    s = _admin(client)
    r = client.post("/api/v1/invites", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201
    uname = _uniq("polretro")
    r = client.post("/api/v1/register", json={"username": uname, "password": "plainletters1", "invite_code": r.json()["code"]})
    assert r.status_code == 201, r.text

    # the policy later demands a symbol — the existing password (without one)
    # is NEVER re-validated: login keeps working
    _set_policy(client, {"min_length": 8, "require_symbol": True})
    assert client.post("/api/v1/login", json={"username": uname, "password": "plainletters1"}).status_code == 200


# ---- 7 · final state: the default is back (ordering contract for later files) ----

def test_final_state_is_default(client):
    assert _public_policy(client) == DEFAULT_POLICY
