"""Protocol-MD tools + resources (docs/skill-serving-plan.md).

Serving tiers — all three read the SAME service (core/skill_rules.py:
DB-first, file-fallback), so the MD is the single source of truth:
  1. INSTRUCTIONS bootstrap (instance.py) — always in context at connect;
  2. resource dokkaebi://skill.md — full MD, read per call (live edits);
  3. tool get_skill_md — universal fallback (tools reach every client).

The resources carry the same auth boundary as the tools: stdio requires the
env token (surface parity — a resource read without identity is refused the
same way a tool call is); on streamable-HTTP the middleware already validated
the bearer for every /mcp request.
"""

import json

from core import service
from core.db import SessionLocal
from core.tools import TOOLS

from ..instance import mcp
from ..runtime import _resolve_token, _run


@mcp.tool(name="get_skill_md", description=TOOLS["get_skill_md"])
def get_skill_md() -> dict:
    """The full protocol MD + provenance ({version, revision, updated, source})."""

    def fn(db, user):
        return service.get_skill_md(db)

    return _run(fn)


def _authorized_view() -> dict:
    """Surface parity with the tools, then one shared read (fresh per call)."""
    _resolve_token()  # raises a readable ToolError when no identity is present
    with SessionLocal() as db:
        return service.get_skill_md(db)


@mcp.resource(
    "dokkaebi://skill.md",
    name="dokkaebi-skill",
    description="Full Dokkaebi agent protocol (Markdown) — read it before your first job call.",
    mime_type="text/markdown",
)
def skill_md_resource() -> str:
    """The full MD, verbatim (a document, not JSON)."""
    return _authorized_view()["content"]


@mcp.resource(
    "dokkaebi://skill/version",
    name="dokkaebi-skill-version",
    description="Cheap version check for the protocol MD — {version, revision, updated, source}.",
    mime_type="application/json",
)
def skill_version_resource() -> str:
    """JSON provenance without the body — for drift checks against a cache."""
    v = _authorized_view()
    return json.dumps(
        {k: v[k] for k in ("version", "revision", "updated", "updated_by", "source")},
        indent=2,
    )
