"""Shared tool-call runtime — token resolution and the authenticated transaction wrapper.

Token resolution (in priority order):
  1. per-request bearer (streamable-HTTP transport);
  2. AGENT CREDENTIAL (Option B, docs/MCP_guardrails-plan.md §6.2): launcher env
     DOKKAEBI_CLIENT_ID + DOKKAEBI_CLIENT_SECRET → a short-lived token is minted
     IN-PROCESS and re-minted when within 5 minutes of expiry — the long-lived
     secret never touches the wire, and a leaked token dies by itself (≤ TTL);
  3. DOKKAEBI_TOKEN environment variable (stdio: an MCP token minted from the
     dashboard's MCP panel — docs/auth-redesign-plan.md §8.1; a dashboard
     SESSION token is refused on the MCP surface, `_run_once`).

Recovery (2026-11-28): a cached agent token can be deleted OUT from under us
server-side — the owning user's dashboard login purges the user's token rows
(core/auth_users._purge_user_tokens deletes user + agent rows alike), as can an
admin token rotation or a password reset. The credential is the trust anchor
(§6.2: the token is a projection of it), so `_run` treats a 401 on the agent
path as "re-mint once and retry" — not as a dead host. A revoked/rotated
credential still fails loudly at mint time with the actionable message.
"""

import os
import time

from pydantic import ValidationError

from mcp.server.mcpserver.exceptions import ToolError

from .auth import _per_request_token

from core import service
from core.db import SessionLocal

# Re-mint margin (docs/MCP_guardrails-plan.md §6.2): "refresh when within 5
# minutes of expiry" — no client-side timer needed.
_REMINT_MARGIN_SECONDS = 300
_agent_mints: dict[str, tuple[str, float]] = {}  # client_id -> (raw_token, expires_epoch)


def _agent_token() -> str | None:
    """Mint (or reuse) a short-lived agent token from the launcher's credential."""
    client_id = os.environ.get("DOKKAEBI_CLIENT_ID", "")
    client_secret = os.environ.get("DOKKAEBI_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        return None
    cached = _agent_mints.get(client_id)
    if cached is not None and cached[1] - _REMINT_MARGIN_SECONDS > time.time():
        return cached[0]
    try:
        with SessionLocal() as db:
            result = service.mint_agent_token(db, client_id, client_secret)
            db.commit()
    except service.ServiceError as e:
        raise ToolError(
            f"[dokkaebi {e.status}] {e.message} — agent credential revoked or rotated; "
            "ask an admin to re-issue it (admin console → agent credentials)"
        ) from None
    ttl = result["expires_in"]  # always int (env default — core/credentials._ttl)
    _agent_mints[client_id] = (result["token"], time.time() + ttl)
    return result["token"]


def _evict_agent_mint() -> None:
    """Drop this host's cached mint so the next resolve re-mints from the credential.
    Called when the server rejects the cached token (row deleted by a login purge,
    token rotation, or a password reset) — the credential is the trust anchor,
    so a fresh mint is the recovery path, not a host restart (§6.2)."""
    client_id = os.environ.get("DOKKAEBI_CLIENT_ID", "")
    if client_id:
        _agent_mints.pop(client_id, None)


def _resolve_token() -> tuple[str, bool]:
    """Identity for this tool call → (token, came_from_agent_cache).
    See the module docstring for the priority order. The flag lets `_run`
    decide whether a 401 is recoverable by re-minting from the credential."""
    token = _per_request_token()
    if token:
        return token, False
    agent_token = _agent_token()
    if agent_token:
        return agent_token, True
    token = os.environ.get("DOKKAEBI_TOKEN", "")
    if not token:
        raise ToolError(
            "no dokkaebi token — stdio: set DOKKAEBI_TOKEN (an MCP token from "
            "the dashboard's MCP panel), or DOKKAEBI_CLIENT_ID + DOKKAEBI_CLIENT_SECRET "
            "(agent credential); streamable-HTTP: send 'Authorization: Bearer <token>'"
        )
    return token, False


def _token() -> str:
    """The token for this context (kept for tracker.py / re-exports)."""
    return _resolve_token()[0]


def _first_validation_error(e: ValidationError) -> str:
    """First problem in human-readable form, e.g.
    'type: Input should be 'progress', 'decision', ...' — what the model needs
    to self-correct."""
    try:
        err = e.errors()[0]
        loc = ".".join(str(p) for p in err.get("loc", ()))
        msg = str(err.get("msg", "invalid value"))
        return f"{loc}: {msg}" if loc else msg
    except Exception:
        return "invalid arguments"


def _run_once(fn, token: str):
    """One authenticate + call + commit. Only `authenticate`'s ServiceError escapes:
    `_run` may retry it with a fresh mint. Failures of the tool body itself are
    converted to ToolError here, exactly as before."""
    with SessionLocal() as db:
        try:
            principal = service.authenticate(db, token)
        except service.ServiceError:
            raise  # auth-level 401 — recoverable when the identity is the agent cache
        if principal.kind not in ("mcp", "agent"):
            # Surface separation (docs/auth-redesign-plan.md §8.1): the stdio
            # DOKKAEBI_TOKEN must be an `mcp` token (or the agent cache) —
            # dashboard SESSION tokens and view_as sessions are REST-only.
            # 401 keeps `_run`'s recovery semantics (no credential to re-mint
            # from here — the message points at the dashboard MCP panel).
            raise service.ServiceError(
                401,
                "this token is not valid on the MCP surface — issue an MCP token "
                "from the dashboard (MCP panel) and set it as DOKKAEBI_TOKEN",
            )
        try:
            result = fn(db, principal.user)  # agent tokens scope to the agent's owning user
        except service.ServiceError as e:
            raise ToolError(f"[dokkaebi {e.status}] {e.message}") from None
        except ValidationError as e:
            raise ToolError(f"[dokkaebi 422] invalid arguments — {_first_validation_error(e)}") from None
        db.commit()  # sessions do NOT auto-commit on context exit
        return result


def _run(fn):
    """Authenticate, run in one transaction, and surface failures so the MODEL can read them.

    Anticipated failures MUST raise `ToolError`: the MCP SDK puts that message into the
    tool result, so the agent sees e.g. "[dokkaebi 409] job is completed" and can recover.
    Any OTHER exception type is masked by the SDK to the bare string
    'Error executing tool <name>' (mcp SDK tools/base.py) — the exact failure mode behind
    the 2026-11-25 'job_log is consistently broken server-side' report (see
    docs/MCP_guardrails-plan.md Part 0).

    401 recovery (2026-11-28): when the identity is the host's own agent token and the
    server rejects it — the row was deleted out from under us (the owning user's
    dashboard login purges the user's token rows, agent rows included) — the cached
    mint is evicted, a fresh token is minted from the long-lived credential, and the
    call is retried ONCE. A second 401 surfaces as-is; a revoked/rotated credential
    already fails at mint time with the actionable message.
    """
    token, from_agent = _resolve_token()
    for attempt in range(2):  # at most ONE recovery re-mint — never a retry loop
        try:
            return _run_once(fn, token)
        except service.ServiceError as e:
            if not (from_agent and e.status == 401 and attempt == 0):
                raise ToolError(f"[dokkaebi {e.status}] {e.message}") from None
            _evict_agent_mint()
            token, from_agent = _resolve_token()  # re-mints from the credential
