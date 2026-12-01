"""Reporting-surface tools (docs/reporting-area-plan.md §5, phase 2) — the
agent path for AI-summary report requests:

    report_requests_pending()   find the work (newest first)
    report_request_get(id)      read the full record + contract (claims it)
    job_log(producing job)      the pre-created job must carry work
    report_feed_submit(...)     TERMINAL — feeds the summary AND closes the job

The plan's dynamic resource `dokkaebi://report/request/<id>` is not expressible
on mcp SDK 2.x (the `@resource` decorator is static-URI only) — the
`report_request_get` tool carries the same payload, which is the required
path anyway (tools reach every client). The prompt below is the optional
convenience for clients that surface prompts: it is argument-free STATIC
instruction text, because the per-request record is data that only the
authenticated tools can fetch.
"""

from core import schemas as s
from core import service
from core.tools import TOOLS

from ..instance import mcp
from ..runtime import _run


@mcp.tool(name="report_requests_pending", description=TOOLS["report_requests_pending"])
def report_requests_pending(agent_id: str = "") -> dict:
    """Pending AI-summary requests for the workspace (newest first).

    `agent_id` (empty = no filter) keeps only requests whose pre-created
    producing job is filed to that agent."""

    def fn(db, user):
        return {"requests": service.pending_requests(db, user, agent_id=agent_id or None)}

    return _run(fn)


@mcp.tool(name="report_request_get", description=TOOLS["report_request_get"])
def report_request_get(request_id: str) -> dict:
    """The full request: record (bounded), timeframe, producing job, contract.
    Reading claims the request (requested → in_progress)."""

    def fn(db, user):
        return service.request_get(db, user, request_id)

    return _run(fn)


@mcp.tool(name="report_feed_submit", description=TOOLS["report_feed_submit"])
def report_feed_submit(request_id: str, agent_id: str, headline: str, details: dict = {}) -> dict:
    """Feed the summary into the report feed and close the producing job —
    the terminal call of the report loop (do NOT job_complete afterwards)."""

    def fn(db, user):
        f = service.feed_submit(
            db, user,
            s.FeedSubmit(request_id=request_id, agent_id=agent_id, headline=headline, details=details),
        )
        return {
            "id": f["id"],
            "state": f["state"],
            "model": f["model"],
            "headline": f["headline"],
            "tokens_in": f["tokens_in"],
            "tokens_out": f["tokens_out"],
            "cost_usd": f["cost_usd"],
            "fed_at": f["fed_at"],
            "job_closed": True,
        }

    return _run(fn)


@mcp.prompt(
    name="ai_summary_request",
    description="Ready-to-run instructions for handling a Dokkaebi AI-summary "
    "report request — use the report_* tools (the per-request record comes "
    "from report_request_get).",
)
def ai_summary_request() -> str:
    """Static contract instructions — argument-free on purpose: the per-request
    record is authenticated data, fetched by the tools, not baked into a prompt."""
    return (
        "A Dokkaebi AI-summary report request is waiting — the project's ludicrous "
        "full record is archived and YOUR model condenses it. Steps:\n"
        "1. report_requests_pending() → pick the newest request.\n"
        "2. report_request_get(request_id) → read the record, the timeframe, and "
        "the PRE-CREATED producing job (this claims the request: requested → in_progress).\n"
        "3. Log your work into THAT producing job with job_log (never create a "
        "duplicate job) — at least one work event, or the close 409s.\n"
        "4. Summarize the record with your own model — the record's own words, "
        "concrete facts, one-sentence headline (≤ 300 chars).\n"
        "5. report_feed_submit(request_id, agent_id, headline, details) — TERMINAL: "
        "it feeds the summary and closes the job in one call. Do NOT call "
        "job_complete after; the job is already closed (a second close 409s)."
    )
