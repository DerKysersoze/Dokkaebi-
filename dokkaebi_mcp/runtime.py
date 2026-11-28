"""Shared tool-call runtime — token resolution and the authenticated transaction wrapper.

Token resolution (in priority order):
  1. per-request bearer (streamable-HTTP transport);
  2. AGENT CREDENTIAL (Option B, docs/MCP_guardrails-plan.md §6.2): launcher env
     DOKKAEBI_CLIENT_ID + DOKKAEBI_CLIENT_SECRET → a short-lived token is minted
     IN-PROCESS and re-minted when within 5 minutes of expiry — the long-lived
     secret never touches the wire, and a leaked token dies by itself (≤ TTL);
  3. DOKKAEBI_TOKEN environment variable (stdio, user workspace token — legacy
     path, still valid but TTL-bound like every user token).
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
    ttl = result["expires_in"]  # None = tokens_never_expire → cache forever (never re-mint)
    _agent_mints[client_id] = (result["token"], float("inf") if ttl is None else time.time() + ttl)
    return result["token"]


def _token() -> str:
    """Identity for this tool call — see module docstring for the priority order."""
    token = _per_request_token() or _agent_token() or os.environ.get("DOKKAEBI_TOKEN", "")
    if not token:
        raise ToolError(
            "no dokkaebi token — stdio: set DOKKAEBI_TOKEN, or DOKKAEBI_CLIENT_ID + "
            "DOKKAEBI_CLIENT_SECRET (agent credential); streamable-HTTP: send "
            "'Authorization: Bearer <token>'"
        )
    return token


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


def _run(fn):
    """Authenticate, run in one transaction, and surface failures so the MODEL can read them.

    Anticipated failures MUST raise `ToolError`: the MCP SDK puts that message into the
    tool result, so the agent sees e.g. "[dokkaebi 409] job is completed" and can recover.
    Any OTHER exception type is masked by the SDK to the bare string
    'Error executing tool <name>' (mcp SDK tools/base.py) — the exact failure mode behind
    the 2026-11-25 'job_log is consistently broken server-side' report (see
    docs/MCP_guardrails-plan.md Part 0).
    """
    with SessionLocal() as db:
        try:
            principal = service.authenticate(db, _token())
            result = fn(db, principal.user)  # agent tokens scope to the agent's owning user
            db.commit()  # sessions do NOT auto-commit on context exit
            return result
        except service.ServiceError as e:
            raise ToolError(f"[dokkaebi {e.status}] {e.message}") from None
        except ValidationError as e:
            raise ToolError(f"[dokkaebi 422] invalid arguments — {_first_validation_error(e)}") from None
