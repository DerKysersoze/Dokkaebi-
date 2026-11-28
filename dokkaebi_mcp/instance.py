"""The shared MCP server instance — created once, imported by every tool module.

`auth` + `token_verifier` wire per-request bearer auth (limitation #5) into the HTTP
transports: AuthenticationMiddleware(BearerAuthBackend) validates every request,
AuthContextMiddleware stores the result for _per_request_token(), and
RequireAuthMiddleware enforces it on /mcp — 401 + WWW-Authenticate otherwise.
stdio is untouched (there is no HTTP middleware there).
"""

from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer  # mcp SDK 2.x (FastMCP was renamed)

from core.config import settings
from core.db import Base, engine

from .auth import DokkaebITokenVerifier
from .tracker import tracker

# Ensure the schema exists even when the MCP server starts before the API
# (e.g. a fresh checkout where nothing has run create_all yet).
Base.metadata.create_all(engine)

INSTRUCTIONS = (
    "You are connected to DOKKAEBI, an observability server for agent work. "
    "This connection and every tool call you make are recorded automatically, so "
    "keep the record useful: log your work as you go. Call agent_register once, "
    "job_create at the start of a unit of work, job_log while you work (progress, "
    "decision, tool_call, artifact, error, note), job_message to mirror the "
    "conversation (the user's prompt when work starts; a short assistant line when "
    "you finish or change direction), job_status for progress/tokens/cost, "
    "job_handoff before your context runs out, and job_complete or job_fail when "
    "the work ends."
)


def _issuer_url() -> str:
    """The issuer origin advertised to MCP clients. A bind address like 0.0.0.0 is not
    a reachable origin, so normalize it to loopback."""
    host = settings.mcp_host or "127.0.0.1"
    if host in ("0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"http://{host}:{settings.mcp_port}"


mcp = MCPServer(
    "dokkaebi",
    instructions=INSTRUCTIONS,
    middleware=[tracker],
    auth=AuthSettings(
        issuer_url=_issuer_url(),
        resource_server_url=None,  # local PAT validation; no RFC 8707 audience check
        required_scopes=["dokkaebi"],
    ),
    token_verifier=DokkaebITokenVerifier(),
)
