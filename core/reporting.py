"""Reporting surface (docs/reporting-area-plan.md) — the AI-summary delegation store.

Phase 1: `create_ai_summary_request` archives the project's `ludicrous` full
record over the USER-SELECTED timeframe (the INPUT — deterministic, no LLM),
files the surface-scoped producing job (hidden from the work board), and
opens the feed row (`state=requested`).
Phase 2 (this module's current surface): the AGENT path —
`pending_requests` (find the work) → `request_get` (read the record +
contract, claims the request) → `feed_submit` (the TERMINAL call: feed the
summary + close the producing job in one transaction).
Phase 3 adds the web reporting surface.

The summarizing model is the USER's — their MCP agent's LLM condenses the
archived record and feeds the summary back. No API key lives in the worker.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from . import jobs as jobs_svc
from . import projects as projects_svc
from .agents import _agent_for_user
from .common import ServiceError, NotFound, SURFACE_REPORTING
from .common import _now
from .schemas import EVENT_DATA_MAX, FEED_HEADLINE_MAX, FeedSubmit, JobClose, JobFail

log = logging.getLogger("dokkaebi.reporting")

# Decision 6 (docs/reporting-area-plan.md): the smallest timeframe is 1 hour.
MIN_SPAN = timedelta(hours=1)

# Phase 4 (docs/reporting-area-plan.md §9 row 4): no AGENT ACTIVITY past this
# threshold ⇒ the request is `stalled`. Deliberately a plain constant (v1,
# kept minimal) — NOT a deployment setting; it can become admin-tunable the
# same way reaper_idle_seconds did (core/settings.py) if it ever needs to be.
STALE_THRESHOLD_SECONDS = 3600

# Phase 2: the record served to the summarizing model is bounded — the
# `ludicrous` full record can be long, and a model context is not a file.
# Truncation is flagged (`record_truncated`) so the agent knows it saw a
# prefix, not the whole record.
RECORD_MAX = 100_000

# Feed states (the lifecycle on a feed row).
FEED_REQUESTED = "requested"
FEED_IN_PROGRESS = "in_progress"
FEED_FED = "fed"
FEED_FAILED = "failed"
FEED_STALLED = "stalled"


def _pick_producing_agent(db: Session, user: m.User, agent_id: str | None) -> m.Agent:
    """The default producer = the user's most recently used agent (the MCP
    connection they are already running); fall back to the oldest registered
    agent. An explicit `agent_id` is validated against ownership (404/403).

    "Most recently used" = the agent on the job with the LATEST EVENT (autoincrement
    id — strict even when created_at ties at second resolution)."""
    if agent_id:
        return _agent_for_user(db, agent_id, user)
    latest = db.execute(
        select(m.Job.agent_id)
        .join(m.Event, m.Event.job_id == m.Job.id)
        .where(m.Job.user_id == user.id)
        .order_by(m.Event.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    agent = db.get(m.Agent, latest) if latest else None
    if agent is None:
        agent = db.scalar(
            select(m.Agent).where(m.Agent.user_id == user.id).order_by(m.Agent.created_at.asc(), m.Agent.id.asc())
        )
    if agent is None:
        raise ServiceError(
            400,
            "no agent registered in this workspace — register one (POST /api/v1/agents) before requesting an AI summary",
        )
    return agent


def create_ai_summary_request(
    db: Session,
    user: m.User,
    name: str,
    range_from: str | None,
    range_to: str | None,
    agent_id: str | None = None,
) -> tuple[m.ReportFeed, m.ProjectSummary, m.Job]:
    """Open an AI-summary request (POST /projects/{name}/ai-summary).

    1) archive the `ludicrous` full record over the user-selected timeframe —
       `summarize_project` (custom-range path: `_parse_range` / `_in_range`),
    2) open the feed row (`state=requested`),
    3) file the surface-scoped producing job (`surface="reporting"` — hidden
       from the work board / rail / search; still fully auditable via the
       job detail view).

    Deliberately NOT routed through `create_job`: its delivered/archived lock
    applies to WORK filed into a board — a summary of a locked board is still
    a legitimate (read-only) report, and the producing job never appears there.
    """
    p = projects_svc.project_for_user(db, user, name)
    r_from, r_to = projects_svc._parse_range(range_from, range_to)
    if r_from is None or r_to is None:
        raise ServiceError(
            400,
            "range_from and range_to are both required (user-selected timeframe — smallest span 1 hour, max = all-time of project)",
        )
    if r_to - r_from < MIN_SPAN:
        raise ServiceError(400, "the timeframe must span at least 1 hour (smallest timeframe)")
    agent = _pick_producing_agent(db, user, agent_id)

    # 1) the input — the project's ludicrous full record over the range.
    source = projects_svc.summarize_project(
        db, user, name, "ludicrous", range_from=range_from, range_to=range_to
    )

    # 2) the feed row (append-only).
    feed = m.ReportFeed(
        project_id=p.id,
        window="custom",
        range_from=r_from,
        range_to=r_to,
        level="ludicrous",
        state=FEED_REQUESTED,
        requester=user.username,
        source_report_id=source.id,
    )
    db.add(feed)
    db.flush()

    # 3) the surface-scoped producing job (pre-created: scope + task + request
    #    link are guaranteed — the agent logs into it, never creates a duplicate).
    job = m.Job(
        user_id=user.id,
        agent_id=agent.id,
        task=(
            f"AI summary report — project '{name}' ({r_from:%Y-%m-%d %H:%M} → {r_to:%Y-%m-%d %H:%M}) — "
            f"summarize the ludicrous full record with your own model and feed the summary back "
            f"(report request {feed.id[:8]})"
        ),
        work_type="custom",
        project=name,
        surface=SURFACE_REPORTING,
        tags=["ai-summary", "reporting-surface"],
        meta={"report_request": feed.id, "source_report": source.id},
    )
    db.add(job)
    db.flush()
    feed.producing_job_id = job.id
    jobs_svc._append_event(
        db, job, "system",
        f"AI-summary request created by {user.username} (report request {feed.id[:8]}) — "
        "surface: reporting (hidden from the work board)",
        {
            "report_request": feed.id,
            "source_report": source.id,
            "range_from": r_from.isoformat(),
            "range_to": r_to.isoformat(),
        },
    )
    return feed, source, job


def feed_view(f: m.ReportFeed) -> dict:
    return {
        "id": f.id,
        "project_id": f.project_id,
        "window": f.window,
        "range_from": f.range_from,
        "range_to": f.range_to,
        "level": f.level,
        "state": f.state,
        "requester": f.requester,
        "source_report_id": f.source_report_id,
        "agent_id": f.agent_id,
        "model": f.model,
        "producing_job_id": f.producing_job_id,
        "headline": f.headline,
        "details": f.details,
        "tokens_in": f.tokens_in,
        "tokens_out": f.tokens_out,
        "cost_usd": float(f.cost_usd) if f.cost_usd is not None else None,
        "template": f.template,
        "created_at": f.created_at,
        "fed_at": f.fed_at,
    }


def list_feed(db: Session, user: m.User, name: str, limit: int = 20) -> list[dict]:
    """The per-project report feed, newest first (append-only — no delete)."""
    p = projects_svc.project_for_user(db, user, name)
    limit = min(max(int(limit), 1), 100)
    rows = db.scalars(
        select(m.ReportFeed)
        .where(m.ReportFeed.project_id == p.id)
        .order_by(m.ReportFeed.created_at.desc(), m.ReportFeed.id.desc())
        .limit(limit)
    ).all()
    return [feed_view(f) for f in rows]


def get_feed(db: Session, user: m.User, name: str, feed_id: str) -> dict:
    """One feed entry, full (headline + details + provenance)."""
    p = projects_svc.project_for_user(db, user, name)
    f = db.scalar(
        select(m.ReportFeed).where(m.ReportFeed.id == feed_id, m.ReportFeed.project_id == p.id)
    )
    if f is None:
        raise NotFound("report feed entry")
    return feed_view(f)


# ---------------------------------------------------------------- agent path
#
# The loop the summarizing agent runs (the "Report requests" section of the
# served protocol MD — docs/skill/dokkaebi-skill.md):
#
#   report_requests_pending()          find the work (newest first)
#   report_request_get(request_id)     read the record + contract — CLAIMS the
#                                     request (requested → in_progress, the
#                                     live in-flight state, decision 2)
#   job_log(producing job)             the session must exist and carry work —
#                                     the job is PRE-CREATED; never duplicate
#   report_feed_submit(...)            TERMINAL: feed the summary and close
#                                     the job in one transaction
#
# The contract below is served verbatim by `request_get` so the tool and the
# MD never drift apart: one source, two consumers.


def _contract() -> dict:
    """The report-request contract — the steps + hard rules the agent follows
    (same content as the served MD's "Report requests" section)."""
    return {
        "steps": [
            "report_request_get(request_id) — read the record, the timeframe, and the producing job (claims the request: requested → in_progress).",
            "Log the work into the PRE-CREATED producing job with job_log — never create a duplicate job; at least one work event, or the close 409s (log it, then retry the submit).",
            "Summarize the record with your own model — the record's own words, concrete facts, one-sentence headline (≤ 300 chars).",
            "report_feed_submit(request_id, agent_id, headline, details) — TERMINAL: feeds the summary into the report feed and closes the producing job in one call. Do NOT then call job_complete (the job is closed; a second close 409s).",
        ],
        "hard_rules": [
            "the request must be yours and in state requested|in_progress (foreign/unknown → 404; already fed → 409 naming the state)",
            f"headline ≤ {FEED_HEADLINE_MAX} chars, details ≤ {EVENT_DATA_MAX:,} serialized (422 names the cap)",
            "agent_id must be a registered agent of your workspace (404 unknown / 403 not yours)",
        ],
        "limits": {
            "headline_max": FEED_HEADLINE_MAX,
            "details_max_serialized": EVENT_DATA_MAX,
            "record_max_chars": RECORD_MAX,
        },
    }


def _request_for_user(db: Session, user: m.User, request_id: str) -> m.ReportFeed:
    """The feed row, scoped to the user's workspace — a foreign or unknown id
    is indistinguishable (404, no existence leak)."""
    f = db.scalar(select(m.ReportFeed).where(m.ReportFeed.id == (request_id or "").strip()))
    if f is None:
        raise NotFound("report request")
    p = db.get(m.Project, f.project_id)
    if p is None or p.owner_id != user.id:
        raise NotFound("report request")
    return f


def pending_requests(db: Session, user: m.User, agent_id: str | None = None) -> list[dict]:
    """Pending AI-summary requests for the workspace (MCP
    `report_requests_pending`) — the agent's "find the work" path.
    Workspace-scoped via the project's owner (the feed is per-user), newest
    first; optional filter: the producing job is this agent's."""
    rows = db.execute(
        select(m.ReportFeed, m.Project.name)
        .join(m.Project, m.Project.id == m.ReportFeed.project_id)
        .where(
            m.Project.owner_id == user.id,
            m.ReportFeed.state.in_((FEED_REQUESTED, FEED_IN_PROGRESS)),
        )
        .order_by(m.ReportFeed.created_at.desc(), m.ReportFeed.id.desc())
    ).all()
    out = []
    for f, name in rows:
        job = db.get(m.Job, f.producing_job_id) if f.producing_job_id else None
        if agent_id and (job is None or job.agent_id != agent_id):
            continue
        out.append({
            "id": f.id,
            "project": name,
            "state": f.state,
            "range_from": f.range_from,
            "range_to": f.range_to,
            "requester": f.requester,
            "producing_job_id": job.id if job is not None else None,
            "job_agent_id": job.agent_id if job is not None else None,
            "created_at": f.created_at,
        })
    return out


def request_get(db: Session, user: m.User, request_id: str) -> dict:
    """One report request for the summarizing agent (MCP
    `report_request_get`): the archived `ludicrous` record (bounded), the
    timeframe, the pre-created producing job, and the contract.

    Reading CLAIMS the request — `requested → in_progress` — so the feed shows
    it in-flight (decision 2: async + a live in-flight state)."""
    f = _request_for_user(db, user, request_id)
    if f.state == FEED_REQUESTED:
        f.state = FEED_IN_PROGRESS  # the claim — from here on the feed shows it in-flight
    p = db.get(m.Project, f.project_id)
    job = db.get(m.Job, f.producing_job_id) if f.producing_job_id else None
    src = db.get(m.ProjectSummary, f.source_report_id) if f.source_report_id else None
    record = src.markdown if src is not None else ""
    truncated = len(record) > RECORD_MAX
    return {
        "id": f.id,
        "project": p.name if p is not None else None,
        "state": f.state,
        "range_from": f.range_from,
        "range_to": f.range_to,
        "level": f.level,
        "requester": f.requester,
        "created_at": f.created_at,
        "producing_job": (
            {
                "id": job.id,
                "task": job.task,
                "status": job.status,
                "progress": job.progress,
                "agent_id": job.agent_id,
                "tokens_in": job.tokens_in,
                "tokens_out": job.tokens_out,
            }
            if job is not None else None
        ),
        "source_report_id": f.source_report_id,
        "record": record[:RECORD_MAX] if truncated else record,
        "record_truncated": truncated,
        "record_max_chars": RECORD_MAX,
        "contract": _contract(),
    }


def feed_submit(db: Session, user: m.User, p: FeedSubmit) -> dict:
    """Feed the agent's summary into the report feed (MCP
    `report_feed_submit`) — the TERMINAL call of the report loop:

    1) the request must be the user's and still open (`requested|in_progress`),
    2) `agent_id` must be the user's registered agent (attribution on the row),
    3) the feed row flips to `fed` — model, headline, details, and the
       producing job's token/cost counters are stamped on the entry,
    4) an OPEN producing job is closed in the SAME transaction
       (`complete_job`, agent channel — the zero-work guard still applies, so a
       job with no logged work 409s and rolls the WHOLE feed back: the agent
       logs the work with `job_log` and retries — self-correcting by design).

    After a successful feed-in the job is completed — do NOT also call
    `job_complete` (a closed job 409s by design)."""
    f = _request_for_user(db, user, p.request_id)
    if f.state not in (FEED_REQUESTED, FEED_IN_PROGRESS):
        raise ServiceError(409, f"report request is {f.state} — only requested|in_progress can be fed")
    agent = _agent_for_user(db, p.agent_id, user)

    f.state = FEED_FED
    f.fed_at = _now()
    f.agent_id = agent.id
    f.model = f"{agent.provider}:{agent.model or 'unknown'}"
    f.headline = p.headline.strip()
    f.details = p.details or None

    job = db.get(m.Job, f.producing_job_id) if f.producing_job_id else None
    if job is not None:
        f.tokens_in = job.tokens_in
        f.tokens_out = job.tokens_out
        f.cost_usd = float(job.cost_usd) if job.cost_usd is not None else None
        if job.status not in ("completed", "failed"):
            jobs_svc.complete_job(
                db, user,
                JobClose(
                    job_id=job.id,
                    summary_note=f"Summary fed into the report feed (request {f.id[:8]})",
                ),
            )  # manual=False (the agent channel) — the zero-work guard applies
    return feed_view(f)


# ---------------------------------------------------------------- worker reaper
#
# Phase 4 (docs/reporting-area-plan.md §9 row 4): a request nobody picks up
# must not sit in `requested|in_progress` forever — the worker reaper flips it
# to `stalled` (visible on the feed, with a retry hint) and FAILS the still-
# open producing job, so no orphaned active job lingers on the auditable trail.
# Mirrors the worker-reaper idiom (worker/main.py `_reap_sessions`,
# core/mcp_sessions.reap_stale_mcp_sessions).


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalize to aware-UTC for safe
    Python-side compares (the same idiom as core/projects.py)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _stall_reason(f: m.ReportFeed, max_stale_seconds: int) -> str:
    secs = int(max_stale_seconds)
    span = f"{secs // 3600} h" if secs % 3600 == 0 else f"{secs} s"
    return f"stalled by reaper — no agent activity past the {span} threshold (report request {f.id[:8]})"


def reap_stalled_requests(db: Session, max_stale_seconds: int = STALE_THRESHOLD_SECONDS) -> int:
    """The worker's report-request reaper: flip feed rows stuck in
    `requested|in_progress` — no agent activity past the threshold — to
    `stalled`, and fail their still-open producing jobs.

    Activity reference: the LATER of the row's `created_at` and the producing
    job's `updated_at` — a job that is still moving (events, handoffs) is not
    stale, even if the row is old. The row flips are committed FIRST and stand
    on their own; failing the jobs is best-effort (each in its own
    try/except + rollback) so one bad close can never lose a flip. Failing
    uses the manual channel — a system close: `job_fail` is exempt from the
    zero-work guard by design, and the failure event keeps the trail
    auditable. Returns the number of rows stalled."""
    cutoff = _now() - timedelta(seconds=int(max_stale_seconds))
    targets: list[tuple[m.ReportFeed, m.Job | None]] = []
    for f in db.scalars(
        select(m.ReportFeed).where(m.ReportFeed.state.in_((FEED_REQUESTED, FEED_IN_PROGRESS)))
    ).all():
        job = db.get(m.Job, f.producing_job_id) if f.producing_job_id else None
        ref = _aware(f.created_at) or _now()
        ju = _aware(job.updated_at) if job is not None else None
        if ju is not None and ju > ref:
            ref = ju
        if ref >= cutoff:
            continue  # fresh — or its producing job is still active
        f.state = FEED_STALLED
        targets.append((f, job))
    if targets:
        db.commit()  # the row flips stand on their own — the job fails below are best-effort
    for f, job in targets:
        if job is None or job.status in ("completed", "failed"):
            continue
        owner = db.get(m.User, job.user_id)
        if owner is None:
            continue
        try:
            jobs_svc.fail_job(
                db,
                owner,
                JobFail(job_id=job.id, reason=_stall_reason(f, max_stale_seconds)),
                manual=True,  # the human/system channel — exempt from the zero-work guard
            )
            db.commit()
        except Exception:
            db.rollback()
            log.warning("report request %s: stalled, but its producing job could not be failed", f.id[:8])
    return len(targets)
