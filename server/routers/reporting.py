"""Reporting-surface routes (docs/reporting-area-plan.md).

Human-only by construction (same as the project routes): opening an AI-summary
request is a HUMAN action. The AGENT side arrives via the MCP surface
(phase 2: report_requests_pending / report_request_get / report_feed_submit) —
none of these endpoints are in the MCP toolset."""
from fastapi import APIRouter, Depends

from core import schemas as s
from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


@router.post("/api/v1/projects/{name}/ai-summary", status_code=201)
def create_ai_summary(name: str, payload: s.AiSummaryRequest, user: AuthUser = Depends(user_dep)) -> dict:
    """Open an AI-summary request over a USER-SELECTED timeframe (smallest
    span 1 hour, max = all-time of project):

    - archives the project's `ludicrous` full record over the range (the INPUT),
    - files the surface-scoped producing job (hidden from the work board),
    - opens the feed row (state=requested).

    The user's MCP agent picks the request up and feeds the summary back —
    the feed entry then flips to `fed` (the dashboard wakes via the WS feed)."""

    def run(db):
        feed, source, job = service.create_ai_summary_request(
            db, user, name, payload.range_from, payload.range_to, payload.agent_id
        )
        v = service.feed_view(feed)
        v["job_id"] = job.id
        v["job_surface"] = job.surface
        v["source_report"] = service.summary_view(source)
        return v

    # user=user → the user's connected WebSocket clients wake AFTER commit
    # (server/deps._with_session), so the reporting feed sees the in-flight
    # entry live — "Start" never blocks.
    return _with_session(run, user=user)


@router.get("/api/v1/projects/{name}/report-feed")
def list_report_feed(name: str, limit: int = 20, user: AuthUser = Depends(user_dep)) -> dict:
    """The per-project report feed (newest first, meta + headline/details —
    append-only, no delete endpoint)."""
    with SessionLocal() as db:
        return {"feed": service.list_feed(db, user, name, limit=limit)}


@router.get("/api/v1/projects/{name}/report-feed/{feed_id}")
def get_report_feed(name: str, feed_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """One feed entry, full (headline + details + provenance + source report)."""
    with SessionLocal() as db:
        v = service.get_feed(db, user, name, feed_id)
        v["source_report"] = service.get_summary(db, user, name, v["source_report_id"])
        return v
