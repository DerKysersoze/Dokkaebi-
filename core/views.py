"""Read-side views: job/event/change projections and listings."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from . import models as m
from . import workflows as wf
from .agents import _agent_for_user
from .common import resolve_folder
from .common import SURFACE_WORK
from .helpers import _events_for_job
from .helpers import _latest_code_change
from .jobs import _job_for_user

def _event_view(e: m.Event) -> dict:
    return {"seq": e.seq, "type": e.type, "text": e.text, "data": e.data, "at": e.created_at}

def _change_view(c: m.CodeChange, comments: list | None = None) -> dict:
    return {
        "id": c.id,
        "job_id": c.job_id,
        "version": c.version,
        "title": c.title,
        "base_sha": c.base_sha,
        "head_sha": c.head_sha,
        "diff": c.diff,
        "diff_truncated": c.diff_truncated,
        "status": c.status,
        "comments": [
            {"user": u.username, "text": cm.text, "at": cm.created_at} for cm, u in (comments or [])
        ],
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }

def _job_view(
    db: Session,
    job: m.Job,
    user: m.User,
    agent: m.Agent | None,
    last_summ: m.Summary | None,
    last_event: m.Event | None,
    change: m.CodeChange | None,
) -> dict:
    view = {
        "id": job.id,
        "task": job.task,
        "status": job.status,
        "progress": job.progress,
        "repo": job.repo,
        "branch": job.branch,
        "user": user.username,
        "agent": {
            "id": agent.id if agent else None,
            "name": agent.name if agent else None,
            "provider": agent.provider if agent else None,
            "model": agent.model if agent else None,
        },
        "headline": last_summ.headline if last_summ else None,
        "digest_model": last_summ.model if last_summ else None,
        "last_event": _event_view(last_event) if last_event else None,
        "code_change": _change_view(change) if change else None,
        "tokens_in": job.tokens_in,
        "tokens_out": job.tokens_out,
        "cost_usd": float(job.cost_usd or 0),
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "finished_at": job.finished_at,
    }

    # Workflow-aware card fields (docs/workflow-job-cards.md). Prefer the
    # precomputed digest (handoff/complete) — scan the event log only when the
    # digest (or a declared type) doesn't already carry the field.
    det = last_summ.details if last_summ and isinstance(last_summ.details, dict) else {}
    has_wt = bool(job.work_type) or (isinstance(det.get("work_type"), str) and det["work_type"] in wf.WORKFLOWS)
    has_facts = bool(wf.facts_to_list(det.get("work_type") or "custom", det.get("facts")))
    has_outcome = isinstance(det.get("outcome"), str) and bool(det.get("outcome", "").strip())
    events = [] if (has_wt and has_facts and has_outcome) else _events_for_job(db, job, limit=200)
    view.update(wf.work_card(job.work_type, events, change is not None, det, job.status, job.fingerprint))
    # Project folder (docs/project-folders.md): the client never re-resolves.
    view["project"] = (job.project or "").strip() or None
    view["folder"] = resolve_folder(job.project, job.repo)
    # Reporting surface (docs/reporting-area-plan.md §3): "reporting" jobs are
    # hidden from board/rail/search (the filters below) but this view stays
    # auditable — the reporting surface and the job detail page read it.
    view["surface"] = job.surface
    # P3 provenance (docs/session-capture.md / docs/md-worklog-format.md): jobs whose
    # events came from an MD work-log import are flagged on the board.
    view["source"] = "imported" if (job.meta or {}).get("worklog_session") else "live"
    # Swarm v2 (docs/swarm-v2.md): delivery-snapshot provenance — a job copied
    # in from a mutual-swarm at delivery (meta.swarm_v2) renders with the dashed
    # ⇌ border on the swarm canvas; null for every other job.
    sv2 = (job.meta or {}).get("swarm_v2")
    view["copied_from"] = sv2.get("copied_from") if isinstance(sv2, dict) else None
    return view

def _last_summary(db: Session, job: m.Job) -> m.Summary | None:
    return db.scalar(
        select(m.Summary).where(m.Summary.job_id == job.id).order_by(m.Summary.created_at.desc(), m.Summary.id.desc())
    )

def _latest_per_job(db: Session, model, job_ids: list[str], order_by) -> dict:
    """One query → {job_id: latest row} via a window function (portable across SQLite/Postgres).

    Used by list_jobs to replace the per-job last-event / summary / code-change lookups
    with three grouped queries total instead of 3×N."""
    if not job_ids:
        return {}
    rn = func.row_number().over(partition_by=model.job_id, order_by=order_by).label("rn")
    sub = (
        select(model.id.label("pk"), model.job_id.label("jid"), rn)
        .where(model.job_id.in_(job_ids))
        .subquery()
    )
    rows = db.scalars(select(model).join(sub, sub.c.pk == model.id).where(sub.c.rn == 1)).all()
    return {r.job_id: r for r in rows}

def list_jobs(
    db: Session,
    user: m.User,
    status: str | None = None,
    agent_id: str | None = None,
    work_type: str | None = None,
    folder: str | None = None,
    limit: int = 50,
) -> list[dict]:
    # ONE filter point (docs/reporting-area-plan.md §3): surface-scoped jobs
    # (surface != "work") never reach the board / rail listings — they belong
    # to the reporting surface. The job detail view (get_job) is deliberately
    # unfiltered, so they remain fully auditable.
    q = select(m.Job).where(m.Job.user_id == user.id, m.Job.surface == SURFACE_WORK)
    if status:
        q = q.where(m.Job.status == status)
    if agent_id:
        _agent_for_user(db, agent_id, user)
        q = q.where(m.Job.agent_id == agent_id)
    jobs = list(db.scalars(q.order_by(m.Job.updated_at.desc()).limit(min(max(int(limit), 1), 200))))
    job_ids = [j.id for j in jobs]
    # Batch the three per-job lookups into one query each (was: 3 queries per job).
    last_events = _latest_per_job(db, m.Event, job_ids, [m.Event.seq.desc()])
    summaries = _latest_per_job(db, m.Summary, job_ids, [m.Summary.created_at.desc(), m.Summary.id.desc()])
    changes = _latest_per_job(db, m.CodeChange, job_ids, [m.CodeChange.version.desc(), m.CodeChange.created_at.desc()])
    out = []
    for job in jobs:
        agent = db.get(m.Agent, job.agent_id)  # identity map — one query total across all jobs
        out.append(_job_view(db, job, user, agent, summaries.get(job.id), last_events.get(job.id), changes.get(job.id)))
    # work_type filter covers declared AND inferred types (see work_card), so it
    # resolves per view rather than as a SQL predicate.
    if work_type:
        out = [v for v in out if v.get("work_type") == work_type]
    # folder resolves per view (same as work_type) so the repo fallback and
    # Unsorted come from the same single source of truth.
    if folder:
        target = folder.strip().lower()
        out = [v for v in out if (v.get("folder") or "").strip().lower() == target]
    # Handoff counts for the board's ⇄ chip — one batched query, not one per job.
    if out:
        ids = [v["id"] for v in out]
        counts = dict(
            db.execute(
                select(m.ContextSnapshot.job_id, func.count(m.ContextSnapshot.id))
                .where(m.ContextSnapshot.job_id.in_(ids))
                .group_by(m.ContextSnapshot.job_id)
            ).all()
        )
        for v in out:
            v["handoff_count"] = int(counts.get(v["id"], 0))
    return out

def get_job(db: Session, user: m.User, job_id: str, after_seq: int = 0, limit: int = 200) -> dict:
    job = _job_for_user(db, job_id, user)
    agent = db.get(m.Agent, job.agent_id)
    last_event = db.scalar(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq.desc()))
    view = _job_view(db, job, user, agent, _last_summary(db, job), last_event, _latest_code_change(db, job))
    events_q = (
        select(m.Event)
        .where(m.Event.job_id == job.id, m.Event.seq > int(after_seq))
        .order_by(m.Event.seq)
        .limit(min(max(int(limit), 1), 1000))
    )
    view["events"] = [_event_view(e) for e in db.scalars(events_q)]
    view["handoff_versions"] = [
        s.version
        for s in db.scalars(select(m.ContextSnapshot).where(m.ContextSnapshot.job_id == job.id).order_by(m.ContextSnapshot.version))
    ]
    view["handoff_count"] = len(view["handoff_versions"])
    return view

def get_context(db: Session, user: m.User, job_id: str, last_events: int = 50) -> dict:
    """The resume surface: everything a successor agent needs to continue the work."""
    job = _job_for_user(db, job_id, user)
    agent = db.get(m.Agent, job.agent_id)
    snap = db.scalar(
        select(m.ContextSnapshot).where(m.ContextSnapshot.job_id == job.id).order_by(m.ContextSnapshot.version.desc())
    )
    events = list(
        db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq.desc()).limit(min(max(last_events, 1), 500)))
    )
    events.reverse()
    change = _latest_code_change(db, job)
    chain = list(
        db.scalars(select(m.ContextSnapshot).where(m.ContextSnapshot.job_id == job.id).order_by(m.ContextSnapshot.version))
    )
    last_event = events[-1] if events else None
    return {
        "job": _job_view(db, job, user, agent, _last_summary(db, job), last_event, change),
        "resume_instructions": (
            "Write context_md to CONTEXT.md in the repo, verify the diff applies against the base, "
            "then continue the work, log progress via job_log, and update the handoff when done."
        ),
        "context_md": snap.context_md if snap else None,
        "diff": snap.diff if snap else None,
        "diff_truncated": snap.diff_truncated if snap else None,
        "snapshot_version": snap.version if snap else 0,
        "last_events": [_event_view(e) for e in events],
        "code_change": _change_view(change) if change else None,
        "handoff_chain": [{"version": s.version, "created_by": s.created_by, "at": s.created_at} for s in chain],
        "handoff_count": len(chain),
    }

def _project_view(p: m.Project, members: list[m.ProjectMember]) -> dict:
    """The optional `project` object on a folder (docs/project-swarm.md)."""
    return {
        "goal": p.goal,
        "goal_set_by": p.goal_set_by,
        "goal_set_at": p.goal_set_at,
        "work_type_allow": p.work_type_allow,
        "members": [
            {"username": mm.username, "role": mm.role, "granted_at": mm.granted_at} for mm in members
        ],
    }

def folders_summary(db: Session, user: m.User) -> list[dict]:
    """The left rail in one pass over the user's jobs. Orphan MCP sessions no
    longer count here — they live in the Admin console (GET /admin/sessions)."""
    by_folder: dict[str, dict] = {}

    def slot(name: str) -> dict:
        return by_folder.setdefault(name, {"name": name, "jobs": 0, "active_jobs": 0})

    # surface filter = the same single rule as list_jobs (reporting jobs are not board work).
    for j in db.scalars(select(m.Job).where(m.Job.user_id == user.id, m.Job.surface == SURFACE_WORK)).all():
        s_ = slot(resolve_folder(j.project, j.repo))
        s_["jobs"] += 1
        if j.status == "active":
            s_["active_jobs"] += 1
    # Project-Swarm metadata (docs/project-swarm.md): an optional `project`
    # object on folders that have a projects row for this user — existing
    # clients (board rail) ignore unknown keys, so the contract stays additive.
    projects = {
        p.name: p for p in db.scalars(select(m.Project).where(m.Project.owner_id == user.id)).all()
    }
    out = list(by_folder.values())
    # Swarm v2 (docs/swarm-v2.md): circles on the Archived / Delivered boards
    # are EXCLUDED from the jobs-derived rail — they live on their own board
    # (rendered via GET /projects with the archived/delivered flags). Their
    # jobs remain fully reachable: job list, job page, the circle's jobs view.
    out = [
        f for f in out
        if not (projects.get(f["name"]) and (projects[f["name"]].archived or projects[f["name"]].delivered))
    ]
    # Unsorted sinks to the bottom, everything else alphabetical.
    out.sort(key=lambda f: (f["name"].lower() == "unsorted", f["name"].lower()))
    if projects:
        by_proj: dict[str, list[m.ProjectMember]] = {}
        for mm in db.scalars(
            select(m.ProjectMember).where(m.ProjectMember.project_id.in_([p.id for p in projects.values()]))
        ).all():
            by_proj.setdefault(mm.project_id, []).append(mm)
        for f in out:
            p = projects.get(f["name"])
            if p is not None:
                mems = by_proj.get(p.id, [])
                mems.sort(key=lambda x: (x.role != "owner", x.username.lower()))
                f["project"] = _project_view(p, mems)
    return out
