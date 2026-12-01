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
from core.db import Base, engine, ensure_jobs_surface

from .auth import DokkaebITokenVerifier
from .tracker import tracker

# Ensure the schema exists even when the MCP server starts before the API
# (e.g. a fresh checkout where nothing has run create_all yet).
Base.metadata.create_all(engine)
# The jobs.surface flag (docs/reporting-area-plan.md §3): create_all never
# ALTERs an existing table — apply the idempotent ADD COLUMN here too, so the
# MCP process is safe even if the API server hasn't restarted yet.
ensure_jobs_surface()

# Tier-1 bootstrap (docs/skill-serving-plan.md): kept SHORT and always in
# context; the FULL protocol lives in the MD and is served on demand (tier 2:
# resource dokkaebi://skill.md; tier 3: tool get_skill_md — same source,
# DB-first with the repo file as seed). Only this string is frozen at process
# start; the MD is read per call, so admin edits are live without a restart.
INSTRUCTIONS = (
    "You are connected to DOKKAEBI, an observability server for agent work — every "
    "connection and tool call is recorded. Before your first job call, fetch the "
    "full protocol: call get_skill_md() or read resource dokkaebi://skill.md. Core "
    "loop: agent_register once, job_create at the start of a unit of work, "
    "job_log while you work, job_message to mirror the conversation, "
    "job_handoff before context runs out, then job_complete or job_fail. Carry "
    "the session unique ID (XXXXX#XXXXXXXXXX) in "
    "tags/meta. The server enforces the protocol's Compliance contract — a "
    "rejection includes a corrective hint; fix the call and resend."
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
