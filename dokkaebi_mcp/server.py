"""Dokkaebi MCP server — the model-agnostic tool surface for agents.

Auth per transport (same user tokens as `POST /api/v1/users`):
  stdio            DOKKAEBI_TOKEN in the client's process environment.
                   Claude Desktop example: examples/claude_desktop.json.
  streamable-HTTP  an `Authorization: Bearer <token>` header on every request —
                   each request is authenticated and attributed to that user
                   (sessions carry the right identity at connect time; a missing
                   or invalid token gets 401 + WWW-Authenticate).

Transports:
  python -m dokkaebi_mcp         # stdio (Claude Desktop / Claude Code)
  python -m dokkaebi_mcp http    # streamable-HTTP (API-based agents, Ollama bridges, ...)

This module is a thin re-export layer over the split package:
  .auth     — per-request bearer auth + token verifier
  .tracker  — SessionTracker middleware + current_session_key context var
  .instance — the shared `mcp` instance (+ INSTRUCTIONS, _issuer_url)
  .runtime  — _token() / _run() tool-call runtime
  .tools/*  — one module per domain; importing them registers tools on `mcp`
"""

from .auth import DokkaebITokenVerifier, _per_request_token
from .instance import INSTRUCTIONS, _issuer_url, mcp
from .runtime import _run, _token
from .tracker import ARGS_DIGEST_LIMIT, SessionTracker, current_session_key, tracker

# Tool modules — imported for their side effect of registering tools on `mcp`.
from .tools.agents import agent_register
from .tools.code_review import code_propose, code_status
from .tools.context import context_get, context_search, query_ask
from .tools.jobs import (
    job_complete,
    job_create,
    job_fail,
    job_handoff,
    job_list,
    job_log,
    job_message,
    job_status,
)

__all__ = [
    "INSTRUCTIONS",
    "ARGS_DIGEST_LIMIT",
    "current_session_key",
    "DokkaebITokenVerifier",
    "SessionTracker",
    "mcp",
    "tracker",
    "_issuer_url",
    "_per_request_token",
    "_run",
    "_token",
    "agent_register",
    "job_create",
    "job_log",
    "job_message",
    "job_status",
    "job_handoff",
    "job_complete",
    "job_fail",
    "job_list",
    "context_get",
    "context_search",
    "query_ask",
    "code_propose",
    "code_status",
]
