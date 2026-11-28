"""Per-request bearer auth for the streamable-HTTP transport (limitation #5).

The SDK's BearerAuthBackend validates `Authorization: Bearer` on every request and stores the result where get_access_token() can read it anywhere inside that request — including sync tool handlers running in worker threads. stdio has no such context, so every read below falls back to DOKKAEBI_TOKEN from the process environment.
"""

from mcp.server.auth.provider import AccessToken

from core import service
from core.db import SessionLocal


def _per_request_token() -> str | None:
    """The bearer token of the current HTTP request (already validated by the SDK's
    auth middleware), or None outside a streamable-HTTP request."""
    try:
        from mcp.server.auth.middleware.auth_context import get_access_token

        at = get_access_token()
    except Exception:  # SDK drift → behave as "no per-request identity"
        return None
    tok = getattr(at, "token", None) if at is not None else None
    return str(tok) if tok else None


class DokkaebITokenVerifier:
    """Bearer validation for the streamable-HTTP transport (limitation #5).

    Accepts exactly what REST and stdio already accept — a valid workspace token from
    `POST /api/v1/users`. Returning None fails closed: RequireAuthMiddleware answers
    401 + WWW-Authenticate before anything runs, so an invalid token can never reach a
    tool handler or a session row.
    """

    async def verify_token(self, token: str):
        if not isinstance(token, str) or not token:
            return None
        try:
            with SessionLocal() as db:
                principal = service.authenticate(db, token)
        except Exception:  # unknown / revoked / expired token → unauthenticated
            return None
        if principal.kind == "agent" and principal.agent is not None:
            # Agent token (Option B): short-lived, minted from the agent's long-lived
            # credential. Subject names the AGENT so sessions stay attributable;
            # the owning user is still what scoping uses (runtime._run).
            return AccessToken(
                token=token,
                client_id=principal.user.username,
                subject=f"agent:{principal.agent.id}",
                scopes=["dokkaebi"],  # matches AuthSettings.required_scopes below
            )
        return AccessToken(
            token=token,
            client_id=principal.user.username,  # principal used for session-ownership checks
            subject=principal.user.id,         # per-user isolation of MCP sessions
            scopes=["dokkaebi"],     # matches AuthSettings.required_scopes below
        )
