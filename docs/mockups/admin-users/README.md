# Admin "Users" section — reset passwords · view-as (read-only) · settings & credentials

> Status: **IMPLEMENTED + E2E-TESTED** (2026-11-28) · `core/password_reset.py`,
> `core/admin_users.py`, `server/deps.py`, `server/routers/admin.py`,
> `web/components/admin/UsersPanel.tsx`, `web/components/board/Login.tsx`,
> `web/components/AppShell.tsx` · tests: `tests/test_admin_users.py` (12 e2e,
> full suite **182 green**) · live-verified against the running gateway (:8100)
> and dashboard (:3000). Mockup: [mockup.html](mockup.html).
> Follows the token/secret conventions of [core/auth_users.py](../../core/auth_users.py)
> (raw shown once, sha256-only, subject-typed tokens) and the one-live-token rule
> of [../invite-codes/README.md](../invite-codes/README.md).

Open [mockup.html](mockup.html) directly in a browser (no build step).

---

## The requirement

A **user admin section** on the Admin page with three functions:

1. **Reset a user's password** — the admin generates an **OTP**; the user enters
   it **into the password field** on the login page and is **required to set a
   new password** — *"the same behavior we have for the new admin account"*
   (the forced `must_change_password` flow from the invite-code feature).
2. **Admin "view as"** — the admin views a user's workspace **as that user**,
   but **READ-ONLY** (cannot delete/modify/change), with a **clear banner**:
   *"you're viewing as 'user' — read only mode"*.
3. **Admin view of a user's configured settings** — but **NOT their MCP client
   secret**; the admin **can revoke** that credential.

## Why (the problem this closes)

Before this, an admin had **no cross-workspace surface at all**: the only user
endpoint was `GET /api/v1/users/me`, and every credential/settings/token service
function was self-scoped. A locked-out user, a misconfigured workspace, or a
leaked agent secret had no admin remedy short of touching the database by hand.
This section adds the three remedies — each reusing an already-approved,
already-tested mechanism instead of inventing a new one.

## Decisions (user-confirmed 2026-11-28)

| # | Decision | Detail |
|---|---|---|
| 1 | **OTP lifetime: 30 min** | `DOKKAEBI_OTP_TTL_MINUTES` (default 30). Short because — unlike the 7-day invite code — the OTP is handed over live, not mailed. |
| 2 | **Kill-live-tokens = admin's toggle, chosen BEFORE reset** | The admin picks ON/OFF when generating the code; the choice is stored on the code row (`kill_live_tokens`) and applied at redemption. **ON** (default): the reset purges the user's live tokens — the old `dkb_` key dies and a fresh login is allowed. **OFF**: their token keeps working — but the one-live-token rule then 409s their next password login until that token dies (the UI states this trade-off). |
| 3 | **View-as lifetime: 2 h** | `DOKKAEBI_VIEW_AS_TTL_HOURS` (default 2). The view-as token is a `Token` row with `subject_type='view_as'` — raw shown once, sha256-only, like every other credential. |
| 4 | **View-as scope: everything, all read-only** | Every authenticated REST route the user can read, resolved to the target's identity. One central guard refuses every `POST/PUT/PATCH/DELETE` with a 403. |
| 5 | **Credentials: revoke only** | The admin sees credential **metadata** (agent, name, created, last-used) and can **revoke**. No admin rotate — the owner rotates their own; the secret is never returned by any endpoint. |
| 6 | **Legacy accounts get a first password** | Token-only accounts (`password_hash` NULL — open signup / seed) can receive their **first** password via OTP reset. User-OK'd (deployment is not real customer data). |

## Data model

```
password_reset_otps (new table)
  id                  PK uuid
  user_id             FK users.id (CASCADE)  — the user the code redeems for
  otp_hash            sha256(raw RST-… code), indexed — the raw code is never stored
  kill_live_tokens    BOOLEAN default 1      — the admin's toggle at mint time
  created_by          FK users.id            — the admin who minted it (attribution)
  expires_at          created_at + DOKKAEBI_OTP_TTL_MINUTES (default 30)
  used_at             NULL until claimed     — atomic one-time claim
  created_at

tokens (existing — no change; new VALUE on subject_type)
  subject_type        'view_as'  +  subject_id = minting admin's user id (audit)
  user_id             the TARGET workspace — so the target's own token purge
                      (next fresh login / rotation / kill-on-reset) retires
                      live view-as sessions, and _live_user_token() (which
                      filters subject_type IN ('user', NULL)) can never count
                      or break on them.
```

Migrations: `migrations/versions/0012_password_reset_otps.py` (alembic record,
same convention as 0008–0011) — the live schema path is `create_all` at gateway
startup, which creates the new table; no existing column changes.

## API

| Method | Path | Auth | Behavior |
|---|---|---|---|
| `GET` | `/api/v1/admin/users` | admin else 403 | The user directory: `id, username, is_admin, has_password, must_change_password, created_at`. Never any password/credential material. |
| `POST` | `/api/v1/admin/users/{id}/password-reset` | admin else 403 | Body `{kill_live_tokens: bool = true}` → 201 `{id, username, otp, expires_at, kill_live_tokens}`. **`otp` is shown once** (30 min, `RST-XXXX-XXXX`). A new mint retires the user's previous unused code. |
| `POST` | `/api/v1/reset-password` | public (username-scoped, like `/change-password`) | `{username, otp, new_password(min 8)}` → 200. 404 unknown user · 401 invalid code (uniform) · 400 already used / expired. Sets the scrypt password, clears `must_change_password`, and — per the code's stored toggle — purges the user's live tokens. |
| `POST` | `/api/v1/admin/users/{id}/view-as` | admin else 403 | → 201 `{username, token, expires_at}` (2 h). **`token` is shown once.** 404 unknown target · 400 self-view. |
| `GET` | `/api/v1/admin/users/{id}/settings` | admin else 403 | The target's user-level settings: effective values + source. `USER_KEYS` hold no secrets (board/digest/strip preferences). |
| `GET` | `/api/v1/admin/users/{id}/credentials` | admin else 403 | The target's agents + credential **metadata** (`agent_id, agent_name, has_credential, credential_name, credential_created_at, credential_last_used_at`). The secret is stored sha256-only and **never** returned. |
| `DELETE` | `/api/v1/admin/users/{id}/agents/{agent_id}/credentials` | admin else 403 | Revoke the active credential (404 when none, 403 when the agent belongs to another workspace). Minted tokens live out their TTL. |
| `GET` | `/api/v1/users/me` | token | Unchanged + new `viewing_as` field: `{viewer_username}` on view-as sessions, `null` otherwise — the banner's source of truth. |

## Flows

**1 · Password reset (OTP).** Admin console → **Users** → row → *reset pw* →
toggle *"invalidate their live token"* (ON by default) → *generate one-time
code* → the raw `RST-…` is shown **once** (copyable). The user opens the login
screen → *"Forgot your password? Reset with an admin code"* → username + code
(**in the password field**) + new password (min 8) → the code is claimed
atomically (conditional UPDATE + rowcount — the same one-time claim as invite
codes) → the password is set (scrypt) → normal login issues the token. Exactly
the shape of the forced-change flow the bootstrapped admin already uses; the
only difference is what proves the actor (a password vs. an admin-minted,
time-boxed, one-time code).

**2 · View-as (read-only).** Admin console → **Users** → *view as* → raw token
shown once (2 h) + **enter view-as →** (backs up the admin's own token, swaps
in the view-as token, opens the board). The shell renders the banner on
**every** page:

> 👁 You're viewing as "bionic" — read-only mode. Every write is refused (403). **[Exit view-as]**

`Exit view-as` restores the backed-up admin token. Refreshing while viewing
keeps the view-as session (the backup survives in `localStorage`); the banner
is always the way out.

**3 · Settings & credentials.** *details* expands the row: the target's
effective settings (value + `saved`/env-source, no secrets exist in user
settings) and the agent credentials table (agent, credential name/age, last
used) with a **revoke secret** button (confirm-prompted). Revoking kills the
secret immediately — already-minted short-lived tokens live out their TTL, the
same rule as self-service revoke.

## Security model (proof-backed)

- **One read-only chokepoint.** `server/deps.py user_dep` checks the request
  method for `kind == "view_as"` principals: `GET/HEAD/OPTIONS` pass (serving
  the target's identity, so every self-scoped service function naturally reads
  the target's data); every mutation 403s *before any service call runs*. Same
  pattern agent tokens already use there (REST 403, MCP-only).
- **One-time + time-boxed OTP.** Atomic claim (concurrent redemptions can't
  both win), raw shown once, sha256-only, 30-min window, one pending code per
  user (a new mint retires the old unused one).
- **View-as tokens can't break the one-live-token rule.** `_live_user_token()`
  filters `subject_type IN ('user', NULL)` — a view-as row is invisible to it;
  and because the row's `user_id` is the TARGET's, the target's next fresh
  login (purge + issue) kills any live view-as sessions.
- **No secret surface.** No endpoint in this feature returns a credential
  secret: `list_agent_credentials` already never does (stored sha256-only),
  and the admin variants pass through it unchanged. The settings registry's
  `USER_KEYS` contain no secret material by construction.
- **Admin tier everywhere.** All six `/admin/users/*` routes 403 without
  `users.is_admin`; the public `/reset-password` is username-scoped like
  `/change-password` and proves the actor with the one-time code.

## Tests

- `tests/test_admin_users.py` — 12 ordered e2e tests through the real HTTP API
  (TestClient → routers → services → SQLite): directory + non-admin 403s; OTP
  lifecycle (shown-once shape, wrong 401, used 400, expired 400, unknown 404,
  kill-ON purges the old token, kill-OFF keeps it + 409s the next login,
  legacy first-password); view-as (gating, scoped reads, write 403s on
  POST/PUT/DELETE, purge-on-fresh-login); settings/credentials (saved value
  visible, secret string provably absent, revoke → old secret can't mint).
  The suite mints its **own** admin (open signup + test-side `is_admin` flip)
  so it never disturbs the bootstrap `admin` state the invite suite asserts on
  — file order can't break either one.
- **Full suite: 182/182 green** (was 170 before this feature).
- **Live verification (2026-11-28):** restarted the stack (`dokkaebi.bat`),
  rebuilt the standalone web, and ran a 27-check script against the running
  gateway + real DB (own scratch user, all checks PASS, scratch user removed
  afterwards).

## Files

| Area | File |
|---|---|
| OTP domain (generate / mint / claim / redeem) | [core/password_reset.py](../../core/password_reset.py) |
| Directory + view-as mint | [core/admin_users.py](../../core/admin_users.py) |
| `Principal.kind='view_as'` + resolution | [core/auth_users.py](../../core/auth_users.py) |
| Model (`PasswordResetOtp`) | [core/models.py](../../core/models.py) |
| Config (`otp_ttl_minutes=30`, `view_as_ttl_hours=2`) | [core/config.py](../../core/config.py) |
| Schemas (`ResetOtpCreate`, `ResetPassword`) | [core/schemas.py](../../core/schemas.py) |
| Read-only guard (`user_dep`) + `AuthUser.is_view_as` | [server/deps.py](../../server/deps.py) |
| REST (7 endpoints + `me.viewing_as`) | [server/routers/admin.py](../../server/routers/admin.py) · [server/routers/users.py](../../server/routers/users.py) |
| Migration record | [migrations/versions/0012_password_reset_otps.py](../../migrations/versions/0012_password_reset_otps.py) |
| Tests (12 e2e) | [tests/test_admin_users.py](../../tests/test_admin_users.py) |
| UI: admin panel (Users section) | [web/components/admin/UsersPanel.tsx](../../web/components/admin/UsersPanel.tsx) |
| UI: page wiring + handlers | [web/app/admin/page.tsx](../../web/app/admin/page.tsx) |
| UI: login reset tab | [web/components/board/Login.tsx](../../web/components/board/Login.tsx) |
| UI: view-as banner (all pages) | [web/components/AppShell.tsx](../../web/components/AppShell.tsx) |
| API client (types + `enterViewAs`/`exitViewAs`) | [web/lib/api.ts](../../web/lib/api.ts) |
