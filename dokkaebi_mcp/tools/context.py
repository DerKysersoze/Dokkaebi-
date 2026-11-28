"""Context / resume tools — get/search prior work and NL ask."""

from typing import Literal, Optional

from ..instance import mcp
from ..runtime import _run

from core import schemas as s
from core import service
from core.tools import TOOLS

# This is a FILTER over existing events — all nine event kinds are legitimate
# filter values (agents also search server-written `system`/`handoff`/`message`).
AnyEventKind = Literal[
    "system", "progress", "decision", "tool_call", "artifact",
    "error", "handoff", "note", "message",
]

@mcp.tool(name="context_get", description=TOOLS["context_get"])
def context_get(job_id: str, last_events: int = 50) -> dict:
    def fn(db, user):
        return service.get_context(db, user, job_id, last_events=last_events)

    return _run(fn)

@mcp.tool(name="context_search", description=TOOLS["context_search"])
def context_search(
    query: str,
    job_id: str = "",
    agent_id: str = "",
    type: Optional[AnyEventKind] = None,
    limit: int = 25,
) -> dict:
    def fn(db, user):
        return {
            "results": service.search(
                db, user,
                s.SearchParams(query=query, job_id=job_id or None, agent_id=agent_id or None, type=type, limit=limit),
            )
        }

    return _run(fn)

@mcp.tool(name="query_ask", description=TOOLS["query_ask"])
def query_ask(question: str) -> dict:
    def fn(db, user):
        return service.ask(db, user, question)

    return _run(fn)
