"""End-to-end: Admin "Users" section (docs/mockups/admin-users/README.md).

Full flow through the REAL HTTP API (TestClient → routers → service → SQLite):

  setup: own admin (open signup + test-side is_admin flip) + target user
    → this suite NEVER touches the bootstrap `admin` account, so
      test_invite_registration.py still sees the fresh admin/admin state
      regardless of file order.

  1 · password reset (one-time OTP)
    → non-admin mint 403 · mint shows raw OTP once (RST-XXXX-XXXX, 30 min)
    → wrong code 401 · used code 400 · expired code 400 · unknown user 404
    → kill_live_tokens=ON  → live tokens (session + mcp) die, fresh login works
    → kill_live_tokens=OFF → live tokens survive; a fresh password login
                            coexists alongside them (no 409 rule, plan §4.5)
    → legacy token-only account gets its FIRST password
  2 · view-as (read-only)
    → non-admin mint 403 · self mint 400
    → me: scoped to target, viewing_as.viewer_username = the admin
    → reads OK (agents list scoped to target) · every write 403 "read-only"
      EXCEPT the single carve-out (plan §4.4): revoking a token of the
      workspace being viewed (reason required, audited, via_view_as=True)
    → target's fresh login NO LONGER purges view-as tokens (plan §5.6);
      the view-as token ends on its own 2 h TTL
  3 · settings / credentials
    → admin reads target's settings (values + source; no secrets in the view)
    → admin lists credentials (metadata; secret string never present)
    → admin revokes → old secret can no longer mint (401 invalid_client)
    → non-admin: every endpoint 403

NOTE: tests are ORDER-SENSITIVE WITHIN THIS FILE by design (same convention as
tests/test_invite_registration.py — one test DB per pytest run).
"""

import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from core.db import SessionLocal
from core import models as m

OTP_RE = re.compile(r"^RST-[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$")
NEW_PW = "R3set-S3cret-Pass!"
PW2 = "S3cond-Pass-999!"
PW3 = "Th1rd-Pass-888!"

# Module state shared across the ordered tests (one test DB per pytest run).
_st = {
    "admin_tok": None, "admin_uid": None, "admin_name": None,
    "tgt_tok": None, "tgt_uid": None, "tgt_name": None,
    "agent_id": None, "agent_secret": None,
}


def _uniq(prefix):
    return f"{prefix}{int(time.time() * 1000)}{time.time_ns() % 10000}"


def _signup(client, prefix) -> tuple:
    uname = _uniq(prefix)
    r = client.post("/api/v1/users", json={"username": uname})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["token"], body["user_id"], uname


def _grant_admin(client, user_id: str) -> None:
    """Test-side admin grant (no API grants admin — chicken and egg)."""
    with SessionLocal() as db:
        u = db.get(m.User, user_id)
        assert u is not None
        u.is_admin = True
        db.commit()


def _ctx(client):
    """Idempotent setup: own admin + target (never the bootstrap account)."""
    if not _st["admin_tok"]:
        tok, uid, uname = _signup(client, "adm")
        _grant_admin(client, uid)
        _st["admin_tok"], _st["admin_uid"], _st["admin_name"] = tok, uid, uname
    if not _st["tgt_tok"]:
        tok, uid, uname = _signup(client, "tgt")
        _st["tgt_tok"], _st["tgt_uid"], _st["tgt_name"] = tok, uid, uname
    return _st


def _ah(tok):
    return {"X-Dokkaebi-Token": tok}


def _force_expire_otp(client, user_id: str) -> None:
    """Backdate ALL pending (unused) OTP rows for the user. Backdating "the
    newest" by `created_at` is a flake: `created_at` is a server default of
    second precision (models.py func.now()), so two mints in the same wall-clock
    second tie and the ordering is arbitrary — the helper could then expire a
    USED row and leave the test's fresh one live (test failed ~2 of 3 full runs
    on 2026-11-28)."""
    with SessionLocal() as db:
        rows = db.scalars(
            select(m.PasswordResetOtp).where(
                m.PasswordResetOtp.user_id == user_id, m.PasswordResetOtp.used_at.is_(None)
            )
        ).all()
        assert rows, "expected a pending OTP row"
        for row in rows:
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()


# ---- 1 · directory + reset-password lifecycle ----

def test_admin_users_list(client):
    s = _ctx(client)
    r = client.get("/api/v1/admin/users", headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    names = {u["username"] for u in r.json()["users"]}
    assert s["admin_name"] in names and s["tgt_name"] in names
    row = next(u for u in r.json()["users"] if u["username"] == s["admin_name"])
    assert row["is_admin"] is True
    # metadata only — never any password/credential material
    assert set(row) == {"id", "username", "is_admin", "has_password", "must_change_password", "created_at"}
    # non-admin cannot read the directory
    r = client.get("/api/v1/admin/users", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text


def test_reset_otp_requires_admin(client):
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["admin_tok"]), json={})
    assert r.status_code == 201, r.text  # default body = kill_live_tokens true


def test_reset_otp_lifecycle_kill_on(client):
    """Mint → wrong 401 → redeem → reuse 400 · old token dies · old password 401
    · new password login 200 (fresh token)."""
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": True})
    assert r.status_code == 201, r.text
    t = r.json()
    assert OTP_RE.match(t["otp"]), t
    assert t["kill_live_tokens"] is True
    assert t["username"] == s["tgt_name"]
    otp, old_tok = t["otp"], s["tgt_tok"]

    # wrong code → 401 (uniform)
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": "RST-ZZZZ-ZZZZ", "new_password": NEW_PW})
    assert r.status_code == 401, r.text

    # redeem → 200
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": otp, "new_password": NEW_PW})
    assert r.status_code == 200, r.text

    # one-time: reuse → 400
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": otp, "new_password": NEW_PW})
    assert r.status_code == 400, r.text
    assert "already used" in r.json()["detail"]

    # kill_live_tokens=ON: the old token is dead
    r = client.get("/api/v1/users/me", headers=_ah(old_tok))
    assert r.status_code == 401, r.text

    # old password no longer works · new password does (fresh token issued)
    r = client.post("/api/v1/login", json={"username": s["tgt_name"], "password": "Whatever-Old-1"})
    assert r.status_code == 401, r.text
    r = client.post("/api/v1/login", json={"username": s["tgt_name"], "password": NEW_PW})
    assert r.status_code == 200, r.text
    _st["tgt_tok"] = r.json()["token"]


def test_reset_otp_expired(client):
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": False})
    assert r.status_code == 201, r.text
    otp = r.json()["otp"]
    _force_expire_otp(client, s["tgt_uid"])
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": otp, "new_password": PW2})
    assert r.status_code == 400, r.text
    assert "expired" in r.json()["detail"]


def test_reset_otp_unknown_user(client):
    r = client.post("/api/v1/reset-password", json={"username": "no-such-user-xyz", "otp": "RST-AAAA-BBBB", "new_password": PW2})
    assert r.status_code == 404, r.text


def test_reset_keeps_token_when_kill_off(client):
    """kill_live_tokens=OFF: the user's live tokens SURVIVE the reset — the
    toggle's only effect is that security invalidation (plan §4.5). Under the
    2026-11-29 model tokens COEXIST, so a fresh password login works right
    alongside the surviving token (no 409 rule). kill_live_tokens=ON is the
    explicit kill: the live tokens die (asserted)."""
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": False})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["kill_live_tokens"] is False
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": t["otp"], "new_password": PW2})
    assert r.status_code == 200, r.text

    # the existing token still authenticates
    r = client.get("/api/v1/users/me", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 200, r.text

    # …and a fresh password login ALSO works — tokens coexist (no 409 rule)
    old_tok = s["tgt_tok"]
    r = client.post("/api/v1/login", json={"username": s["tgt_name"], "password": PW2})
    assert r.status_code == 200, r.text
    s["tgt_tok"] = r.json()["token"]
    assert client.get("/api/v1/users/me", headers=_ah(old_tok)).status_code == 200  # old token still live

    # …whereas kill ON is the explicit security kill: the live tokens die
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": True})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/reset-password", json={"username": s["tgt_name"], "otp": r.json()["otp"], "new_password": PW3})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/users/me", headers=_ah(s["tgt_tok"])).status_code == 401  # killed
    r = client.post("/api/v1/login", json={"username": s["tgt_name"], "password": PW3})
    assert r.status_code == 200, r.text
    _st["tgt_tok"] = r.json()["token"]


def test_reset_sets_first_password_on_legacy_account(client):
    """A token-only (password-less) account gets its FIRST password via reset —
    the approved legacy-account path."""
    s = _ctx(client)
    tok, uid, uname = _signup(client, "legacy")
    assert client.get("/api/v1/users/me", headers=_ah(tok)).json().get("must_change_password") is not True
    r = client.post(f"/api/v1/admin/users/{uid}/password-reset", headers=_ah(s["admin_tok"]), json={"kill_live_tokens": True})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/reset-password", json={"username": uname, "otp": r.json()["otp"], "new_password": "Legacy-Pw-123!"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/login", json={"username": uname, "password": "Legacy-Pw-123!"})
    assert r.status_code == 200, r.text


# ---- 2 · view-as (read-only) ----

def test_viewas_gating(client):
    s = _ctx(client)
    # non-admin cannot mint
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/view-as", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text
    # an admin cannot mint a view-as over THEMSELVES
    r = client.post(f"/api/v1/admin/users/{s['admin_uid']}/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 400, r.text
    # unknown target → 404
    r = client.post("/api/v1/admin/users/00000000-0000-0000-0000-000000000000/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 404, r.text


def test_viewas_readonly_and_scoped(client):
    """View-as token: reads resolve to the TARGET workspace (scoped), every
    mutation 403s with the read-only message, and /users/me flags the session."""
    s = _ctx(client)
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201, r.text
    va = r.json()
    assert va["username"] == s["tgt_name"]
    assert va["token"].startswith("dkb_")
    H = _ah(va["token"])

    # /users/me: identity = the target, session flagged with the minting admin
    r = client.get("/api/v1/users/me", headers=H)
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["username"] == s["tgt_name"]
    assert me["viewing_as"] == {"viewer_username": s["admin_name"]}

    # scoping fixtures: one agent per workspace — the view-as list must show
    # ONLY the target's agents (the admin's own must not leak in)
    r = client.post("/api/v1/agents", headers=_ah(s["admin_tok"]), json={"name": _uniq("admagent"), "provider": "custom"})
    assert r.status_code == 201, r.text
    adm_agent = r.json()
    r = client.post("/api/v1/agents", headers=_ah(s["tgt_tok"]), json={"name": _uniq("tgtagent"), "provider": "custom"})
    assert r.status_code == 201, r.text
    tgt_agent = r.json()

    r = client.get("/api/v1/agents", headers=H)
    assert r.status_code == 200, r.text
    names = [a["name"] for a in r.json()["agents"]]
    assert tgt_agent["name"] in names      # the target's agent is visible
    assert adm_agent["name"] not in names  # the admin's own agent is NOT

    # every mutation shape 403s with the read-only message — EXCEPT the single
    # carve-out below (plan §4.4; the deps.py whitelist is exact-route)
    for method, path, body in [
        ("POST", "/api/v1/agents", {"name": _uniq("x"), "provider": "custom"}),
        ("PUT", "/api/v1/settings", {"sessions_strip_limit": 2}),
        ("POST", f"/api/v1/admin/users/{s['tgt_uid']}/password-reset", {"kill_live_tokens": False}),
        ("DELETE", "/api/v1/mcp-tokens/00000000-0000-0000-0000-000000000000", None),  # self-revoke is NOT the carve-out
    ]:
        r = client.request(method, path, headers=H, json=body if method in ("POST", "PUT") else None)
        assert r.status_code == 403, f"{method} {path} → {r.status_code}: {r.text}"
        assert "read-only" in r.json()["detail"], r.text

    # the carve-out: view-as CAN revoke a token of the workspace being viewed
    # (reason required; the audit row is attributed to the minting admin)
    tgt_mcp = client.post("/api/v1/mcp-tokens", headers=_ah(s["tgt_tok"])).json()["token"]
    from core.common import hash_key
    with SessionLocal() as db:
        mcp_row = db.scalar(select(m.Token).where(m.Token.key_hash == hash_key(tgt_mcp)))
        mcp_row_id = mcp_row.id
    r = client.request(
        "DELETE",
        f"/api/v1/admin/users/{s['tgt_uid']}/tokens/{mcp_row_id}",
        headers=H,
        json={"reason": "suspected leak (view-as carve-out test)"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["via_view_as"] is True
    assert body["reason"] == "suspected leak (view-as carve-out test)"
    # the target's token is dead, and the audit row is visible
    rows = client.get("/api/v1/mcp-tokens", headers=_ah(s["tgt_tok"])).json()["tokens"]
    assert all(x["id"] != mcp_row_id for x in rows)
    audit = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/token-revocations", headers=H).json()["revocations"]
    assert audit[0]["via_view_as"] is True and "suspected leak" in audit[0]["reason"]
    assert audit[0]["revoked_by_username"] == s["admin_name"]


def test_viewas_survives_target_fresh_login(client):
    """The target's fresh login NO LONGER purges tokens (plan §5.6 — the
    login-purge path is gone with the one-live-token rule), so a live view-as
    session SURVIVES it. The view-as token ends on its own 2 h TTL instead —
    a non-expiring view-as would be a standing privilege-escalation artifact
    (plan §7.3), which is why the TTL is kept."""
    s = _ctx(client)
    # 1 · mint a view-as token
    r = client.post(f"/api/v1/admin/users/{s['tgt_uid']}/view-as", headers=_ah(s["admin_tok"]))
    assert r.status_code == 201, r.text
    va = r.json()["token"]
    assert client.get("/api/v1/users/me", headers=_ah(va)).status_code == 200
    # 2 · target logs in fresh — under the 2026-11-29 model this purges NOTHING
    r = client.post("/api/v1/login", json={"username": s["tgt_name"], "password": PW3})
    assert r.status_code == 200, r.text
    _st["tgt_tok"] = r.json()["token"]
    # 3 · the view-as token is STILL alive (it dies only on its 2 h TTL)
    r = client.get("/api/v1/users/me", headers=_ah(va))
    assert r.status_code == 200, r.text


# ---- 3 · settings / credentials ----

def test_settings_admin_view(client):
    """Admin reads the target's effective settings (values + source) — and the
    view provably contains no secret material."""
    s = _ctx(client)
    # the target saves an override
    r = client.put("/api/v1/settings", headers=_ah(s["tgt_tok"]), json={"sessions_strip_limit": 7})
    assert r.status_code == 200, r.text
    # admin reads it
    r = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/settings", headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == s["tgt_name"]
    rows = {x["key"]: x for x in body["settings"]}
    assert set(rows) == {"board_default_filter", "board_group_by_workflow", "sessions_strip_visible", "sessions_strip_limit", "digest_pref"}
    assert rows["sessions_strip_limit"]["value"] == 7
    assert rows["sessions_strip_limit"]["source"] == "saved"
    # no secret material anywhere in the payload
    assert "secret" not in r.text.lower()
    # non-admin cannot read another user's settings
    r = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/settings", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text


def test_credentials_admin_view_and_revoke(client):
    """Admin sees the target's credential METADATA (never the secret) and can
    revoke it; the revoked secret then cannot mint tokens."""
    s = _ctx(client)
    # target registers an agent + issues its credential (secret shown once)
    r = client.post("/api/v1/agents", headers=_ah(s["tgt_tok"]), json={"name": _uniq("credagent"), "provider": "custom"})
    assert r.status_code == 201, r.text
    agent = r.json()
    r = client.post(f"/api/v1/agents/{agent['id']}/credentials", headers=_ah(s["tgt_tok"]), json={"name": "e2e"})
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    assert secret.startswith("dkb_sc_")
    _st["agent_id"], _st["agent_secret"] = agent["id"], secret

    # admin lists credentials — metadata only, the secret string is absent
    r = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/credentials", headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    body = r.json()
    cred = next(c for c in body["credentials"] if c["agent_id"] == agent["id"])
    assert cred["has_credential"] is True
    assert cred["agent_name"] == agent["name"]
    assert secret not in r.text  # the raw secret must never appear

    # non-admin cannot list/revoke
    r = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/credentials", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text
    r = client.delete(f"/api/v1/admin/users/{s['tgt_uid']}/agents/{agent['id']}/credentials", headers=_ah(s["tgt_tok"]))
    assert r.status_code == 403, r.text

    # admin revokes → the old secret dies (no more token minting)
    r = client.delete(f"/api/v1/admin/users/{s['tgt_uid']}/agents/{agent['id']}/credentials", headers=_ah(s["admin_tok"]))
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/oauth/token", json={"grant_type": "client_credentials", "client_id": agent["id"], "client_secret": secret})
    assert r.status_code == 401, r.text
    # metadata now shows no active credential
    r = client.get(f"/api/v1/admin/users/{s['tgt_uid']}/credentials", headers=_ah(s["admin_tok"]))
    cred = next(c for c in r.json()["credentials"] if c["agent_id"] == agent["id"])
    assert cred["has_credential"] is False
