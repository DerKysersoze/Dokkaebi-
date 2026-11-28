# Invite-code user creation — "one code, one workspace, seven days"

> Status: **IMPLEMENTED + E2E-TESTED** (2026-11-28) · `core/invites.py`,
> `server/routers/users.py`, `web/components/board/Login.tsx`,
> `web/components/admin/InvitesPanel.tsx` · tests: `tests/test_invite_registration.py`
> (15 e2e, full suite 169 green). Mockup: [mockup.html](mockup.html).
> Follows the token/secret conventions of [core/auth_users.py](../../core/auth_users.py)
> and the admin tier of [../admin-area/README.md](../admin-area/README.md).

Open [mockup.html](mockup.html) directly in a browser (no build step).

---

## The requirement

User creation requires an **admin** to mint an **invite code** that is

1. **one-time use** — a code registers exactly one user, ever;
2. **time-boxed** — expires **7 days** after creation if unused;
3. used as the third leg of a **username / password / invite code** combo.

## Why (the problem this closes)

Open signup (`POST /api/v1/users`, username only, token returned) shipped as
*"v1 test mode … set false when you add real auth"* ([core/config.py](../../core/config.py)).
Anyone could open a workspace; there was no password at all — the raw token
**was** the identity. Invite codes + passwords make account creation a
deliberate, admin-mediated act while keeping the existing token model for
day-to-day auth (tokens stay the machine credential; passwords become the
human credential).

## Decisions (user-confirmed 2026-11-28)

| # | Decision | Detail |
|---|---|---|
| 1 | **UI: full wiring, not just a mockup** | Design doc + static HTML mockup **and** the live Next.js screens: sign in / create account / forced change-password on the board login ([web/components/board/Login.tsx](../../web/components/board/Login.tsx)), **Invite codes** panel in the Admin console ([web/components/admin/InvitesPanel.tsx](../../web/components/admin/InvitesPanel.tsx)). |
| 2 | **Open signup OFF by default** | `DOKKAEBI_ALLOW_OPEN_SIGNUP` default flips to `false` (it was the "test mode" flag). `tests/conftest.py` pins it `true` so the legacy token-fixture flows keep working. |
| 3 | **Bootstrap admin account** | Every server start guarantees an `admin` / `admin` workspace (`is_admin`, `must_change_password`). Login with the default password **403s before any token is issued**; the first act is `POST /api/v1/change-password`. The seed script (`scripts/seed.py --admin`) remains a dev tool, not the bootstrap. |
| 4 | **Login keeps the 409 rule** | The one-live-token model is unchanged: while a valid token exists, `POST /api/v1/login` returns 409 — use the stored raw key or rotate from the admin console. Password login only *adds* the credential check in front of that rule. |
| 5 | **KDF: stdlib `scrypt`** | `hashlib.scrypt` (N=2¹⁵, r=8, p=1, 16-byte random salt, 64-byte output) → `scrypt$N$r$p$salt$hash`. Zero new dependencies (requirements.txt stays at 9 packages); constant-time compare via `hmac.compare_digest`. |
| 6 | **Raw codes shown once** | Same convention as tokens: the raw `DOK-…` string is returned exactly once (at mint); only its sha256 is stored (`code_hash`). The list endpoint returns metadata + `used_by`, never the code. |

## Data model

```
users (existing + 2 columns)
  password_hash        VARCHAR(255) NULL    scrypt$N$r$p$salt$hash · NULL = legacy token-only user
  must_change_password BOOLEAN   default 0  set on the bootstrapped admin until first change

invite_codes (new table)
  id                  PK uuid
  code_hash           sha256(raw code), indexed   — raw code is never stored
  created_by          FK users.id                 — the admin who minted it (attribution)
  expires_at          created_at + DOKKAEBI_INVITE_TTL_DAYS (default 7)
  used_at             NULL until claimed
  used_by_user_id     NULL until claimed         — the registrant (audit)
  created_at
```

Migrations: `migrations/versions/0011_invite_codes.py` (alembic record) + the
idempotent live-path `_migrate_invite_auth()` in [server/main.py](../../server/main.py)
(same pattern as `_migrate_token_subjects`); fresh installs get the table from
`create_all`.

## API

| Method | Path | Auth | Behavior |
|---|---|---|---|
| `POST` | `/api/v1/invites` | admin (`users.is_admin`) else 403 | Mint → `{id, code, expires_at}`. **`code` is shown once.** |
| `GET` | `/api/v1/invites` | admin | Newest-first rows: `created_at`, `expires_at`, `used_at`, `used_by`, `status ∈ active·used·expired`. Never the raw code. |
| `DELETE` | `/api/v1/invites/{id}` | admin | Revoke an UNUSED code → 200. 409 if already used (audit row kept). 404 unknown. |
| `POST` | `/api/v1/register` | public | `{username, password, invite_code}` → 201 `{username, user_id, token}`. 400 invalid/used/expired code · 409 username taken · 422 password < 8 chars. |
| `POST` | `/api/v1/login` | public | `{username, password}` → 200 `{username, token}`. **401 uniform** (unknown user / no password / wrong password) · **403 `password change required`** (no token issued) · **409** while a valid token exists (existing rule). |
| `POST` | `/api/v1/change-password` | public (username-scoped) | `{username, current_password, new_password(min 8)}` → 200 `{changed: true}`. 404 unknown · 400 legacy token-only account · 401 wrong current. Clears `must_change_password`. |
| `POST` | `/api/v1/users` | public | **Legacy open signup — OFF by default** (`DOKKAEBI_ALLOW_OPEN_SIGNUP=false`), dev/test only. |
| `GET` | `/api/v1/users/me` | token | Unchanged + new `must_change_password` field. |

## Flows

**First run (bootstrap).** Server start: no `admin` user → create `admin`/`admin`
(`is_admin`, `must_change_password`), **purge the auto-issued token** (otherwise
the 409 rule would lock the admin out of their first login), commit.
Idempotent — a no-op once the account exists.

```
admin ──POST /login {admin, admin}──▶ 403 "password change required" (no token)
admin ──POST /change-password {admin, admin, <strong>}──▶ 200
admin ──POST /login {admin, <strong>}──▶ 200 token (one-live-token rule from here on)
```

**Invite + register.**

```
admin ──POST /invites──▶ 201 {code: DOK-XXXXX-XXXXX-XXXXX-XXXXX, expires_at: +7d}   ← shown once
bob   ──POST /register {username, password, code}──▶ 201 {token}
        server: claim = UPDATE invite_codes SET used_at, used_by_user_id
                          WHERE id=? AND used_at IS NULL AND expires_at > now
                          → rowcount 1 or roll back user+token and 400
carol ──POST /register {…, same code}──▶ 400 "already used"
```

**Expiry.** `expires_at = created_at + 7d` (env `DOKKAEBI_INVITE_TTL_DAYS`);
enforced in the claim's WHERE clause and in the pre-check. A code that expires
in the same instant as a competing claim loses to the rowcount check.

**Legacy users.** Accounts made by open signup / seed script have
`password_hash NULL`: they keep authenticating with their tokens; password
endpoints return 401/400 for them (no enumeration — login is uniform 401).

## Security notes

- **One-time use is atomic** — the claim is a single conditional UPDATE with a
  rowcount check (no read-then-write window); a failed registration (taken
  username, expired code) never consumes the code.
- **Secrets**: raw code shown once + sha256-only storage (token convention);
  passwords scrypt (memory-hard, per-user salt); login 401 is uniform across
  unknown-user / no-password / wrong-password.
- **No token before the default password is gone**: `must_change_password`
  403s *before* token issuance, so the bootstrap `admin`/`admin` state can
  never hold a live credential.
- **Admin gate**: mint/list/revoke are `users.is_admin` (403 otherwise) — the
  same deployment-tier pattern as deployment settings.
- **Audit**: used codes keep their row forever (`used_at`, `used_by_user_id`);
  only unused codes can be revoked.

## E2E proof

`tests/test_invite_registration.py` — 15 tests through the real HTTP API
(TestClient → routers → service → SQLite), ordered to walk the state machine:

```
✓ bootstrap admin requires password change (403, no token issued)
✓ change-password then login → admin token (is_admin via /me)
✓ non-admin cannot mint or list invites (403)
✓ admin mints invite (DOK-… shape, ~7d expiry)
✓ register with username+password+code → 201 + working token
✓ same code again → 400 already used (one-time) · list shows used_by
✓ expired code → 400 expired (DB time-shift) · code not consumed
✓ revoke unused code → usable no more (400 invalid)
✓ revoke used code → 409 (audit row kept)
✓ failed registration (taken username) does NOT consume the code
✓ login: wrong password → 401 (uniform, no enumeration)
✓ login while a valid token exists → 409 (existing rule)
✓ open signup disabled by default → 403
✓ change-password unknown user → 404
✓ register short password → 422

Full suite: 169 passed (no regressions) · web: next build ✓ (6 routes)
```

## Files

| Area | File |
|---|---|
| Domain (KDF, mint, claim, login, bootstrap) | [core/invites.py](../../core/invites.py) |
| Models | [core/models.py](../../core/models.py) (`User.password_hash`, `User.must_change_password`, `InviteCode`) |
| Schemas | [core/schemas.py](../../core/schemas.py) (`UserRegister`, `UserLogin`, `ChangePassword`) |
| Config | [core/config.py](../../core/config.py) (`allow_open_signup=false`, `invite_ttl_days=7`) |
| REST | [server/routers/users.py](../../server/routers/users.py) (6 endpoints) |
| Boot | [server/main.py](../../server/main.py) (`_migrate_invite_auth`, `_seed_bootstrap_admin`) |
| Migration record | [migrations/versions/0011_invite_codes.py](../../migrations/versions/0011_invite_codes.py) |
| Tests | [tests/test_invite_registration.py](../../tests/test_invite_registration.py) |
| UI login/register/change | [web/components/board/Login.tsx](../../web/components/board/Login.tsx) |
| UI admin panel | [web/components/admin/InvitesPanel.tsx](../../web/components/admin/InvitesPanel.tsx) · [web/app/admin/page.tsx](../../web/app/admin/page.tsx) |
| API client | [web/lib/api.ts](../../web/lib/api.ts) (`login`, `register`, `changePassword`, `invites`, `createInvite`, `revokeInvite`) |
