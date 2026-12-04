"""Project-Swarm domain (docs/project-swarm.md): goals (endstates), work-type
filters, sharing pips, and the archived multi-level reports.

Human-only by construction — none of these functions are exposed in the MCP
toolset (core/tools.py), so agents can log work inside a project but can never
set its goal, change its sharing, or request its reports."""

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import llm
from . import models as m
from . import workflows as wf
from .common import Forbidden, NotFound, ServiceError, _check_project_name, _now
from .jobs import _job_for_user

# 2026-11-27 (user-approved): short/medium retired as redundant — detailed
# (stakeholder) + ludicrous (full record) only. Archived rows may still carry
# older levels; this gate constrains NEW generation (summarize_project).
LEVELS = ("detailed", "ludicrous")
KINDS = ("project", "mutual")  # docs/swarm-v2.md R3: project (goal required) | mutual (job bucket, goal-free)
WINDOW_HOURS = {"1h": 1, "1d": 24, "1w": 168, "1q": 720}  # 1q = 90 days
LEVEL_MAX_TOKENS = {"detailed": 1600}  # only LLM-path level (ludicrous is structured, no LLM)
LEVEL_EVENT_CAPS = {"detailed": 40}  # events per job in the prompt
GOAL_MAX = 4000

SUMMARY_SYSTEM = (
    "You are Dokkaebi's project report engine. Summarize AI-agent work inside ONE project "
    "for a human who needs to understand what has been done toward the project's goal. "
    "Use ONLY the provided data. Be honest about what was NOT done. "
    "Write clean markdown (short headings + bullet lists). Reference jobs as (job·short_id)."
)

LEVEL_INSTRUCTIONS = {
    # (short/medium instructions retired 2026-11-27 with the levels themselves)
    "detailed": (
        "Write a ~600-word working review: a section per job (what happened, key evidence "
        "from the event log, outcome, cost), then cross-job themes, a timeline for the "
        "window, a goal-coverage verdict (MET / PARTIAL / NOT STARTED, with reasons), "
        "risks, and open questions."
    ),
}


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalize to aware-UTC for safe compares."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _check_allowlist(allow: list[str] | None) -> list[str] | None:
    if allow is None:
        return None
    out: list[str] = []
    for key in allow:
        if not isinstance(key, str) or key not in wf.WORKFLOWS:
            raise ServiceError(400, f"unknown work type: {key!r} (allowed: {', '.join(wf.WORKFLOW_KEYS)})")
        if key not in out:
            out.append(key)
    return out


def project_for_user(db: Session, user: m.User, name: str) -> m.Project:
    p = db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == (name or "").strip()))
    if p is None:
        raise NotFound("project")
    return p


# ---------------------------------------------------------------- views

def member_view(mm: m.ProjectMember) -> dict:
    return {
        "username": mm.username,
        "role": mm.role,
        "granted_by": mm.granted_by,
        "granted_at": mm.granted_at,
    }


def _members_with_owner(db: Session, p: m.Project) -> list[dict]:
    """member_view list with the owner always present (first).

    The creator is pinned as owner by design (create_project), but projects
    created before that rule landed have no owner member row at all — the
    "shared with" surface (grid bucket pips, the project-detail card) would
    then be missing the owner. Synthesize it from created_by instead of
    backfilling data."""
    out = [member_view(mm) for mm in _members_for(db, p.id)]
    if not any(x["role"] == "owner" for x in out) and p.created_by:
        out.insert(0, {"username": p.created_by, "role": "owner", "granted_by": p.created_by, "granted_at": p.created_at})
    return out


def _summary_meta(s: m.ProjectSummary) -> dict:
    return {
        "id": s.id,
        "level": s.level,
        "window": s.window,
        # Swarm v2 (R1c): custom range bounds (null for preset windows)
        "range_from": s.range_from,
        "range_to": s.range_to,
        "model": s.model,
        "job_count": s.job_count,
        "event_count": s.event_count,
        "created_by": s.created_by,
        "created_at": s.created_at,
    }


def summary_view(s: m.ProjectSummary) -> dict:
    v = _summary_meta(s)
    v["markdown"] = s.markdown
    return v


def _members_for(db: Session, project_id: str) -> list[m.ProjectMember]:
    members = list(db.scalars(select(m.ProjectMember).where(m.ProjectMember.project_id == project_id)).all())
    members.sort(key=lambda x: (x.role != "owner", x.username.lower()))
    return members


def list_projects(db: Session, user: m.User) -> list[dict]:
    """All projects for this user, meta only (GET /projects).

    Includes 0-job projects — /folders is jobs-derived and will not list them,
    so the swarm canvas unions the two to know which circles to draw. The
    create form also reads the names here for collision awareness.
    Swarm v2 (docs/swarm-v2.md): adds kind + board state (archived / delivered)
    so the canvas can route every circle to the right board."""
    out: list[dict] = []
    for p in db.scalars(select(m.Project).where(m.Project.owner_id == user.id).order_by(m.Project.name.asc())).all():
        out.append(
            {
                "name": p.name,
                "kind": p.kind,
                "goal": p.goal,
                "goal_set_by": p.goal_set_by,
                "goal_set_at": p.goal_set_at,
                "work_type_allow": p.work_type_allow,
                "members": [{"username": mm["username"], "role": mm["role"], "granted_at": mm["granted_at"]} for mm in _members_with_owner(db, p)],
                "archived": p.archived,
                "archived_by": p.archived_by,
                "archived_at": p.archived_at,
                "delivered": p.delivered,
                "delivered_by": p.delivered_by,
                "delivered_at": p.delivered_at,
                "merged_into": p.merged_into,
                "job_count": db.scalar(select(func.count(m.Job.id)).where(m.Job.user_id == user.id, m.Job.project == p.name)) or 0,
                "shared_in_count": db.scalar(select(func.count(m.JobLink.id)).where(m.JobLink.project_id == p.id)) or 0,
                "summary_count": db.scalar(select(func.count(m.ProjectSummary.id)).where(m.ProjectSummary.project_id == p.id)) or 0,
                "created_at": p.created_at,
                "updated_at": p.updated_at,
            }
        )
    return out


def _project_row(db: Session, user: m.User, name: str) -> m.Project | None:
    """Non-raising project lookup (shared-link math needs safe lookups)."""
    return db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == (name or "").strip()))


def _job_share_view(db: Session, user: m.User, j: m.Job) -> dict:
    """A job + the project bubbles that USE it (job_links) — the swarm canvas
    draws the ⇌ lines from this (docs/swarm-v2.md R3)."""
    names: list[str] = []
    for l in db.scalars(select(m.JobLink).where(m.JobLink.job_id == j.id).order_by(m.JobLink.linked_at)).all():
        pr = db.get(m.Project, l.project_id)
        if pr is not None and pr.owner_id == user.id:
            names.append(pr.name)
    return {
        "job_id": j.id,
        "task": j.task,
        "status": j.status,
        "work_type": j.work_type,
        "home": j.project,  # the bucket (mutual) name while shared; the project name once moved
        "shared_with": names,
        "updated_at": j.updated_at,
    }


def _circle_jobs_view(db: Session, user: m.User, p: m.Project) -> list[dict]:
    """The jobs a circle shows on the swarm canvas (docs/swarm-v2.md):
    - mutual  -> bucket members (jobs home'd here) + which projects use each;
    - project -> its own jobs + shared-in jobs (home'd in a bucket, linked here).
    """
    out: list[dict] = []
    seen: set[str] = set()
    for j in _folder_jobs(db, user, p):
        out.append(_job_share_view(db, user, j))
        seen.add(j.id)
    for l in db.scalars(select(m.JobLink).where(m.JobLink.project_id == p.id)).all():
        j = db.get(m.Job, l.job_id)
        if j is None or j.id in seen:
            continue
        if j.project:
            home = _project_row(db, user, j.project)
            if home is None or home.kind != "mutual":
                continue  # stale link (job left the bucket) — skip, don't show
        out.append(_job_share_view(db, user, j))
        seen.add(j.id)
    return out


def project_view(db: Session, user: m.User, p: m.Project) -> dict:
    """Full project detail (GET /projects/{name}). Swarm v2: adds kind, board
    state (archived / delivered / undeliver-reason), merge lineage, and the
    circle's jobs (bucket members or own+shared-in) with their ⇌ links."""
    last = db.scalar(
        select(m.ProjectSummary)
        .where(m.ProjectSummary.project_id == p.id)
        .order_by(m.ProjectSummary.created_at.desc(), m.ProjectSummary.id.desc())
    )
    return {
        "name": p.name,
        "kind": p.kind,
        "goal": p.goal,
        "goal_set_by": p.goal_set_by,
        "goal_set_at": p.goal_set_at,
        "goal_history": p.goal_history or [],
        "rename_history": p.rename_history or [],
        "work_type_allow": p.work_type_allow,
        "members": _members_with_owner(db, p),
        "archived": p.archived,
        "archived_by": p.archived_by,
        "archived_at": p.archived_at,
        "delivered": p.delivered,
        "delivered_by": p.delivered_by,
        "delivered_at": p.delivered_at,
        "undelivered_by": p.undelivered_by,
        "undelivered_at": p.undelivered_at,
        "undelivered_reason": p.undelivered_reason,
        "merged_into": p.merged_into,
        "merged_at": p.merged_at,
        "merged_by": p.merged_by,
        "jobs": _circle_jobs_view(db, user, p),
        "created_by": p.created_by,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
        "summary_count": db.scalar(select(func.count(m.ProjectSummary.id)).where(m.ProjectSummary.project_id == p.id)) or 0,
        "latest_summary": _summary_meta(last) if last else None,
    }


# ---------------------------------------------------------------- mutations

def create_project(
    db: Session,
    user: m.User,
    name: str,
    goal: str = "",
    work_type_allow: list[str] | None = None,
    kind: str = "project",
) -> m.Project:
    """Create a circle (docs/swarm-v2.md R2/R3, Q5 locked):
    - kind="project" — the goal (human-set endstate) is REQUIRED; 400 without one.
    - kind="mutual"  — a job bucket, goal-free by design; a goal is REJECTED.
    Grandfathering: projects created before v2 may stay goal-less; new ones may not."""
    if kind not in KINDS:
        raise ServiceError(400, f"unknown kind: {kind!r} (allowed: {', '.join(KINDS)})")
    name = _check_project_name(name)
    if not name:
        raise ServiceError(400, "project name required")
    g = (goal or "").strip()[:GOAL_MAX]
    if kind == "project" and not g:
        raise ServiceError(400, "goal required — a project needs a human-set endstate (or create a mutual-swarm: a job bucket with no goal)")
    if kind == "mutual" and g:
        raise ServiceError(400, "mutual-swarm has no goal — it is a job bucket (remove the goal)")
    allow = _check_allowlist(work_type_allow)
    if db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == name)) is not None:
        raise ServiceError(409, "project exists")
    p = m.Project(owner_id=user.id, name=name, work_type_allow=allow, created_by=user.username, kind=kind)
    if kind == "project":
        p.goal = g
        p.goal_set_by = user.username
        p.goal_set_at = _now()
        p.goal_history = [{"text": g, "set_by": user.username, "set_at": p.goal_set_at.isoformat()}]
    db.add(p)
    db.flush()
    # The creator is pinned as owner (never removable — accountability).
    db.add(m.ProjectMember(project_id=p.id, user_id=user.id, username=user.username, role="owner", granted_by=user.username))
    db.flush()
    return p


def rename_project(db: Session, user: m.User, old_name: str, new_name: str) -> m.Project:
    """Rename a circle (item 1, docs/ui-qol-plan.md; approved 2026-11-25).
    The name is the assignment key, so the rename cascades in ONE transaction:
    projects.name → jobs.project (string key) → other projects' merged_into
    lineage. JobLink / ProjectMember / ProjectSummary reference project_id FKs
    and are unaffected. goal_history / rename_history text may quote old names
    — acceptable, it's a log. Access: owner or member may rename (plan §1);
    404 unknown name (the lookup is not owner-scoped), 403 otherwise."""
    old = (old_name or "").strip()
    new = _check_project_name(new_name)  # reserved 'unsorted' → 409
    if not new:
        raise ServiceError(400, "project name required")
    p = db.scalar(select(m.Project).where(m.Project.owner_id == user.id, m.Project.name == old))
    if p is None:
        # exists under another owner? a shared member may still rename; a stranger may not
        p = db.scalar(select(m.Project).where(m.Project.name == old))
        if p is None:
            raise NotFound("project")
        if (
            db.scalar(select(m.ProjectMember).where(m.ProjectMember.project_id == p.id, m.ProjectMember.user_id == user.id))
            is None
        ):
            raise Forbidden("not your project and you are not a member — only the owner or a shared member can rename")
    if new == p.name:
        return p  # no-op: same name → no history row
    if db.scalar(select(m.Project).where(m.Project.owner_id == p.owner_id, m.Project.name == new)) is not None:
        raise ServiceError(409, "project exists")
    when = _now()
    history = list(p.rename_history or [])
    history.append({"from": p.name, "to": new, "renamed_by": user.username, "renamed_at": when.isoformat()})
    p.name = new
    p.rename_history = history
    # cascade the assignment key (same session — commits atomically with the rename)
    db.execute(m.Job.__table__.update().where(m.Job.project == old).values(project=new))
    db.execute(
        m.Project.__table__.update()
        .where(m.Project.merged_into == old, m.Project.id != p.id)
        .values(merged_into=new)
    )
    db.flush()
    return p


def set_goal(db: Session, user: m.User, name: str, goal: str) -> m.Project:
    """Replace the goal (docs/swarm-v2.md R2, Q5 locked): replace-able, NEVER
    clearable — a blank goal is 400 (the endstate must always be defined). 
    goal_history is the append-only log of every goal state with who/when.
    Mutual-swarms have no goal at all (400)."""
    p = project_for_user(db, user, name)
    if p.kind == "mutual":
        raise ServiceError(400, "mutual-swarm has no goal — buckets are goal-free by design")
    new = (goal or "").strip()[:GOAL_MAX]
    if not new:
        raise ServiceError(400, "goal cannot be cleared — set a replacement (goal_history keeps every state)")
    p.goal = new
    p.goal_set_by = user.username
    p.goal_set_at = _now()
    history = list(p.goal_history or [])
    history.append({"text": new, "set_by": user.username, "set_at": p.goal_set_at.isoformat()})
    p.goal_history = history
    db.flush()
    return p


def set_work_type_allow(db: Session, user: m.User, name: str, allow: list[str] | None) -> m.Project:
    p = project_for_user(db, user, name)
    p.work_type_allow = _check_allowlist(allow)
    db.flush()
    return p


def add_member(db: Session, user: m.User, name: str, username: str) -> m.ProjectMember:
    p = project_for_user(db, user, name)
    target = (username or "").strip()[:64]
    if not target:
        raise ServiceError(400, "username required")
    tuser = db.scalar(select(m.User).where(m.User.username == target))
    if tuser is None:
        raise NotFound("user")
    if (
        db.scalar(select(m.ProjectMember).where(m.ProjectMember.project_id == p.id, m.ProjectMember.user_id == tuser.id))
        is not None
    ):
        raise ServiceError(409, "already a member")
    mm = m.ProjectMember(project_id=p.id, user_id=tuser.id, username=target, role="member", granted_by=user.username)
    db.add(mm)
    db.flush()
    return mm


def remove_member(db: Session, user: m.User, name: str, username: str) -> None:
    p = project_for_user(db, user, name)
    mm = db.scalar(
        select(m.ProjectMember)
        .where(m.ProjectMember.project_id == p.id, m.ProjectMember.username == (username or "").strip())
    )
    if mm is None:
        raise ServiceError(409, "not a member")
    if mm.role == "owner":
        raise Forbidden("the owner pip is pinned — share with someone else first if you need to leave")
    db.delete(mm)


def get_project(db: Session, user: m.User, name: str) -> dict:
    return project_view(db, user, project_for_user(db, user, name))


# ---------------------------------------------------------------- swarm v2 board state (docs/swarm-v2.md)

def archive_project(db: Session, user: m.User, name: str, merged_into: str | None = None) -> m.Project:
    """Active -> archived (human-only). Optional merge lineage: `merged_into`
    must be a same-kind circle on the ACTIVE board (project->project, mutual->
    mutual; project->mutual is not allowed — Q2 locked). The lineage record
    (who/when/into) stays for audit until the circle's next merge supersedes it."""
    p = project_for_user(db, user, name)
    if p.delivered:
        raise ServiceError(409, "delivered (locked) — mark it undelivered before archiving")
    if p.archived:
        raise ServiceError(409, "already archived")
    if merged_into:
        t = _project_row(db, user, merged_into)
        if t is None:
            raise NotFound("merge target project")
        if t.id == p.id:
            raise ServiceError(400, "cannot merge a circle into itself")
        if t.kind != p.kind:
            raise ServiceError(400, f"merge is {p.kind}->{p.kind} only — project->mutual is not allowed (Q2)")
        if t.delivered:
            raise ServiceError(409, "merge target is delivered (locked)")
        if t.archived:
            raise ServiceError(409, "merge target must be on the active board")
    p.archived = True
    p.archived_by = user.username
    p.archived_at = _now()
    if merged_into:
        p.merged_into = (merged_into or "").strip()[:120]
        p.merged_at = p.archived_at
        p.merged_by = user.username
    db.flush()
    return p


def unarchive_project(db: Session, user: m.User, name: str) -> m.Project:
    """Archived -> active. The merged_into lineage record stays (audit trail);
    the circle's next merge supersedes it (Q6). Undo-merge is the documented
    client sequence: unarchive + move the jobs back."""
    p = project_for_user(db, user, name)
    if not p.archived:
        raise ServiceError(409, "not archived")
    if p.delivered:
        raise ServiceError(409, "delivered (locked) — use mark undelivered instead")
    p.archived = False
    p.archived_by = None
    p.archived_at = None
    db.flush()
    return p


def deliver_project(db: Session, user: m.User, name: str) -> m.Project:
    """Active -> delivered (HUMAN-ONLY — projects only, Q3 locked).

    Delivered is a LOCKED record state: read-only surface (reports + details),
    never a merge target, no job moves in (move_job/create_job refuse it).
    Shared bucket jobs are COPIED IN so the record is self-contained: the copy
    is home'd in the project (meta carries the swarm_v2 snapshot provenance —
    the dashed ⇌ border), the original stays in its bucket, and the link rows
    are removed (the copy replaced them). Marking undelivered reverts this."""
    p = project_for_user(db, user, name)
    if p.kind != "project":
        raise ServiceError(400, "only projects can be delivered — a mutual-swarm is a bucket (it stays active or archived)")
    if p.delivered:
        raise ServiceError(409, "already delivered")
    if p.archived:
        raise ServiceError(409, "archived — unarchive it before marking delivered")
    links = list(db.scalars(select(m.JobLink).where(m.JobLink.project_id == p.id)).all())
    copied = 0
    for l in links:
        j = db.get(m.Job, l.job_id)
        if j is None:
            db.delete(l)
            continue
        home = _project_row(db, user, (j.project or ""))
        if home is None or home.kind != "mutual":
            db.delete(l)  # stale link — the job no longer lives in a bucket
            continue
        db.add(
            m.Job(
                user_id=j.user_id,
                agent_id=j.agent_id,
                task=j.task,
                status=j.status,
                progress=j.progress,
                tokens_in=j.tokens_in,
                tokens_out=j.tokens_out,
                cost_usd=j.cost_usd,
                repo=j.repo,
                branch=j.branch,
                base_sha=j.base_sha,
                tags=list(j.tags or []),
                meta={
                    **(j.meta or {}),
                    "swarm_v2": {"copy_of": j.id, "copied_from": home.name, "copied_at": _now().isoformat()},
                },
                work_type=j.work_type,
                project=p.name,
            )
        )
        db.delete(l)
        copied += 1
    p.delivered = True
    p.delivered_by = user.username
    p.delivered_at = _now()
    db.flush()
    return p


def restore_project(db: Session, user: m.User, name: str, reason: str) -> m.Project:
    """Delivered -> active (HUMAN-ONLY). A REASON IS REQUIRED (min 5 chars) —
    recorded with who/when for accountability (visible in details). Reverts
    the delivery snapshot: the copied jobs are removed and the originals' ⇌
    links are re-established (the link lines come back)."""
    p = project_for_user(db, user, name)
    if not p.delivered:
        raise ServiceError(409, "not delivered")
    r = (reason or "").strip()
    if len(r) < 5:
        raise ServiceError(400, "a reason (min 5 chars) is required to mark undelivered — it is recorded for accountability")
    restored = 0
    for c in _folder_jobs(db, user, p):
        sv = (c.meta or {}).get("swarm_v2") or {}
        if not sv.get("copy_of"):
            continue
        orig = db.get(m.Job, sv["copy_of"])
        if orig is not None:
            home = _project_row(db, user, (orig.project or ""))
            if home is not None and home.kind == "mutual":
                exists = db.scalar(select(m.JobLink.id).where(m.JobLink.job_id == orig.id, m.JobLink.project_id == p.id))
                if exists is None:
                    db.add(m.JobLink(job_id=orig.id, project_id=p.id, linked_by=user.username))
        db.delete(c)  # the snapshot copy — the original (with its live events) stands in
        restored += 1
    p.delivered = False
    p.delivered_by = None
    p.delivered_at = None
    p.undelivered_by = user.username
    p.undelivered_at = _now()
    p.undelivered_reason = r[:4000]
    db.flush()
    return p


def delete_project(db: Session, user: m.User, name: str) -> None:
    """HARD DELETE from Dokkaebi (human-only, offered on the Archived board —
    the archived state is the safety gate). The circle disappears from every
    board and CANNOT be recovered (the confirm dialog says so in red).

    The WORK is kept: its job cards return to the unsorted tray (project=None).
    Shared links pointing at it are removed; its archived reports are removed
    (append-only applies to reports of LIVING projects — a hard delete is the
    explicit exception, chosen knowingly by a human)."""
    p = project_for_user(db, user, name)
    if not p.archived:
        raise ServiceError(409, "archive the project first — delete is offered on the Archived board (safety gate)")
    for j in db.scalars(select(m.Job).where(m.Job.user_id == user.id, m.Job.project == p.name)).all():
        j.project = None  # back to the unsorted tray — the work itself is kept
    for l in list(db.scalars(select(m.JobLink).where(m.JobLink.project_id == p.id)).all()):
        db.delete(l)
    for s in list(db.scalars(select(m.ProjectSummary).where(m.ProjectSummary.project_id == p.id)).all()):
        db.delete(s)
    for mm in list(db.scalars(select(m.ProjectMember).where(m.ProjectMember.project_id == p.id)).all()):
        db.delete(mm)
    db.delete(p)
    db.flush()


# ---------------------------------------------------------------- swarm v2 job links (share out of a bucket)

def link_job(db: Session, user: m.User, job_id: str, name: str) -> m.JobLink:
    """Share a BUCKET job with a project bubble (R3 locked): the job stays in
    its mutual-swarm bucket and a link is created — the bubble \u201cuses\u201d it.

    Rules (enforced server-side, not just in the canvas):
    - the job's home MUST be a mutual-swarm bucket (links share work OUT of
      buckets; a job home'd in a project is not shared — move it instead);
    - the target MUST be a kind="project" circle (a mutual is a bucket, not a
      consumer);
    - delivered targets are LOCKED (no shared work enters a delivered project);
    - idempotent: an existing link is returned as-is (already shared)."""
    job = _job_for_user(db, job_id, user)
    p = project_for_user(db, user, name)
    if p.kind != "project":
        raise ServiceError(400, "links point at projects only — a mutual-swarm is a bucket, not a consumer")
    if p.delivered:
        raise ServiceError(409, "delivered (locked) — shared work cannot be added to a delivered project")
    home = _project_row(db, user, (job.project or ""))
    if home is None or home.kind != "mutual":
        raise ServiceError(400, "this job is not in a mutual-swarm bucket — links only share work out of buckets (move the job instead)")
    existing = db.scalar(select(m.JobLink).where(m.JobLink.job_id == job.id, m.JobLink.project_id == p.id))
    if existing is not None:
        return existing
    l = m.JobLink(job_id=job.id, project_id=p.id, linked_by=user.username)
    db.add(l)
    db.flush()
    return l


def unlink_job(db: Session, user: m.User, job_id: str, name: str) -> None:
    """Un-share: remove the bucket-job -> project link. The job stays in its
    bucket; its other links (if any) are untouched."""
    job = _job_for_user(db, job_id, user)
    p = project_for_user(db, user, name)
    l = db.scalar(select(m.JobLink).where(m.JobLink.job_id == job.id, m.JobLink.project_id == p.id))
    if l is None:
        raise NotFound("link")
    db.delete(l)
    db.flush()


# ---------------------------------------------------------------- reports

def _folder_jobs(db: Session, user: m.User, p: m.Project) -> list[m.Job]:
    """Every job in the project (same resolution the canvas uses: explicit
    project string), newest first."""
    return list(
        db.scalars(
            select(m.Job).where(m.Job.user_id == user.id, m.Job.project == p.name).order_by(m.Job.updated_at.desc())
        ).all()
    )


def _in_window(jobs: list[m.Job], window: str) -> tuple[list[m.Job], int]:
    cutoff = _now() - timedelta(hours=WINDOW_HOURS[window])
    scope = [j for j in jobs if (_aware(j.updated_at) or cutoff) >= cutoff]
    return scope, len(jobs)


def _parse_range(range_from: str | None, range_to: str | None) -> tuple[datetime | None, datetime | None]:
    """Swarm v2 (R1c): validate a custom report range. Both or neither; ISO 8601;
    from < to; to <= now (5 s clock skew); span 1 minute .. 2 years."""
    if (range_from is None) != (range_to is None):
        raise ServiceError(400, "custom range needs BOTH range_from and range_to")
    if range_from is None or range_to is None:
        return None, None
    try:
        f = _aware(datetime.fromisoformat(range_from))
        t = _aware(datetime.fromisoformat(range_to))
    except ValueError:
        raise ServiceError(400, "range_from / range_to must be ISO 8601 datetimes (e.g. 2026-11-24T09:00)")
    if f >= t:
        raise ServiceError(400, "range_from must be before range_to")
    if t > _now() + timedelta(seconds=5):
        raise ServiceError(400, "range_to cannot be in the future")
    span = t - f
    if span < timedelta(minutes=1):
        raise ServiceError(400, "custom range must span at least 1 minute")
    if span > timedelta(days=730):
        raise ServiceError(400, "custom range must span at most 2 years")
    return f, t


def _in_range(jobs: list[m.Job], r_from: datetime, r_to: datetime) -> tuple[list[m.Job], int]:
    scope = [j for j in jobs if r_from <= (_aware(j.updated_at) or r_from) <= r_to]
    return scope, len(jobs)


def _job_evidence(db: Session, job: m.Job, cap: int) -> str:
    agent = db.get(m.Agent, job.agent_id)
    lines = [
        f"### job·{job.id[:8]} | {job.task[:200]}",
        (
            f"work_type: {job.work_type or '(not declared)'} | status: {job.status} | progress: {job.progress}% | "
            f"agent: {agent.name if agent else '?'}{(' (' + agent.provider + ')' if agent and agent.provider else '')} | "
            f"cost: ${float(job.cost_usd or 0):.4f} | tokens: {job.tokens_in} in / {job.tokens_out} out"
        ),
        f"created: {job.created_at} | updated: {job.updated_at} | finished: {job.finished_at or 'still open'}",
    ]
    head = db.scalar(
        select(m.Summary.headline)
        .where(m.Summary.job_id == job.id)
        .order_by(m.Summary.created_at.desc(), m.Summary.id.desc())
    )
    if head:
        lines.append(f"digest: {head[:160]}")
    if cap:
        events = list(
            db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq.desc()).limit(cap)).all()
        )
        events.reverse()
        for e in events:
            data = ""
            if e.data:
                try:
                    data = " data=" + json.dumps(e.data, default=str)[:200]
                except (TypeError, ValueError):
                    data = ""
            lines.append(f"  [{e.seq}] {e.type}: {e.text[:300]}{data}")
    return "\n".join(lines)


def _report_prompt(
    db: Session, p: m.Project, window: str, level: str, in_scope: list[m.Job], total: int, event_total: int
) -> str:
    lines = [
        f"PROJECT: {p.name}",
        f"GOAL (endstate, human-set): {p.goal or '(no goal set)'}",
        f"ACCEPTABLE WORK TYPES: {', '.join(p.work_type_allow) if p.work_type_allow else 'all types'}",
        f"WINDOW: {window} | jobs active in window: {len(in_scope)} of {total} in project | events included: {event_total}",
        "JOB LOG (newest first):",
    ]
    for j in in_scope:
        lines.append(_job_evidence(db, j, LEVEL_EVENT_CAPS.get(level, 15)))
    lines += ["", LEVEL_INSTRUCTIONS[level]]
    return "\n".join(lines)


def _template_report(
    db: Session, p: m.Project, window: str, level: str, in_scope: list[m.Job], total: int, event_total: int
) -> str:
    """Offline fallback (no LLM reachable) — deterministic, still honest.
    The report is archived exactly like an LLM one (model='template')."""
    lines = [
        f"# {p.name} — {level} report (window {window}, offline template)",
        "",
        f"**Goal:** {p.goal or '(no goal set)'}",
        f"**Scope:** {len(in_scope)} of {total} project jobs active in window · {event_total} events included",
        "",
        "## Status breakdown",
    ]
    by_status: dict[str, int] = {}
    for j in in_scope:
        by_status[j.status] = by_status.get(j.status, 0) + 1
    if by_status:
        for status, n in sorted(by_status.items()):
            lines.append(f"- {status}: {n}")
    else:
        lines.append("- (no activity in window)")
    lines += ["", "## Jobs in window"]
    for j in in_scope:
        agent = db.get(m.Agent, j.agent_id)
        allow = p.work_type_allow
        flag = " · ⚠ outside work-type filter" if allow and j.work_type and j.work_type not in allow else ""
        lines.append(f"- **job·{j.id[:8]}** ({j.work_type or 'n/a'}{flag}) — {j.task[:140]} — `{j.status}`, {agent.name if agent else '?'}, ${float(j.cost_usd or 0):.4f}")
        last = db.scalar(
            select(m.Event.text).where(m.Event.job_id == j.id, m.Event.type != "system").order_by(m.Event.seq.desc())
        )
        if last:
            lines.append(f"  - last: {last[:160]}")
    lines += ["", "_Generated offline — no LLM was reachable. Re-run for an LLM-written report._"]
    return "\n".join(lines)


def _ludicrous_report(
    db: Session, user: m.User, p: m.Project, in_scope: list[m.Job], total: int, event_total: int, window: str
) -> str:
    """The full record — every job, every event, all data. Deterministic: no LLM
    (an LLM would be truncated), still organized. `model='structured'`."""
    scope_ids = {j.id for j in in_scope}
    lines = [
        f"# {p.name} — ludicrous report (window {window})",
        "",
        f"_Full structured record — all data, generated by Dokkaebi. Scope: {len(in_scope)} of {total} project jobs "
        f"active in window · {event_total} in-window events. The per-job event logs below include EVERY recorded event._",
        "",
        "## Project",
        f"- goal: {p.goal or '(no goal set)'}",
        f"- goal set by: {p.goal_set_by or '—'}{(' at ' + p.goal_set_at.isoformat()) if p.goal_set_at else ''}",
        f"- acceptable work types: {', '.join(p.work_type_allow) if p.work_type_allow else 'all types'}",
        f"- created by: {p.created_by} on {p.created_at}",
        f"- updated: {p.updated_at}",
        "",
        "## Goal history",
    ]
    if p.goal_history:
        for i, h in enumerate(p.goal_history, 1):
            lines.append(f"{i}. {h.get('text')} — set by {h.get('set_by')} {h.get('set_at') or ''}")
    else:
        lines.append("(none yet)")
    lines += ["", "## Shared with"]
    members = _members_for(db, p.id)
    if members:
        for mm in members:
            lines.append(f"- {mm.username} — {mm.role}, granted by {mm.granted_by or '—'} {mm.granted_at or ''}")
    else:
        lines.append("(nobody yet)")
    all_jobs = _folder_jobs(db, user, p)
    lines += ["", f"## Jobs (all {len(all_jobs)} in project, newest first)"]
    for j in all_jobs:
        agent = db.get(m.Agent, j.agent_id)
        in_win = " · in window" if j.id in scope_ids else ""
        lines += [
            "",
            f"### job·{j.id[:8]}{in_win} — {j.task}",
            f"- work_type: {j.work_type or '(not declared)'} | status: {j.status} | progress: {j.progress}%",
            f"- agent: {agent.name if agent else '?'}{(' (' + agent.provider + ')' if agent and agent.provider else '')} | user: {user.username}",
            f"- repo: {j.repo or '—'} @ {j.branch or '—'} | base_sha: {j.base_sha or '—'}",
            f"- tokens: {j.tokens_in} in / {j.tokens_out} out | cost: ${float(j.cost_usd or 0):.4f}",
            f"- created: {j.created_at} | updated: {j.updated_at} | finished: {j.finished_at or 'still open'}",
            f"- tags: {j.tags or []} | meta: {j.meta or {}}",
            f"- full id: {j.id}",
        ]
        events = list(db.scalars(select(m.Event).where(m.Event.job_id == j.id).order_by(m.Event.seq)).all())
        lines.append(f"- events: {len(events)} total")
        for e in events:
            data = ""
            if e.data:
                try:
                    data = " | data=" + json.dumps(e.data, default=str)[:500]
                except (TypeError, ValueError):
                    data = " | data=(unserializable)"
            lines.append(f"  - [{e.seq}] {e.type}: {e.text}{data}")
    if all_jobs:
        snaps = list(
            db.scalars(
                select(m.ContextSnapshot)
                .where(m.ContextSnapshot.job_id.in_([j.id for j in all_jobs]))
                .order_by(m.ContextSnapshot.job_id, m.ContextSnapshot.version)
            ).all()
        )
        lines += ["", "## Handoff snapshots"]
        if snaps:
            for row in snaps:
                lines.append(
                    f"- job·{row.job_id[:8]} v{row.version} by {row.created_by or '—'} at {row.created_at} — "
                    f"context {len(row.context_md)} chars, diff {len(row.diff)} chars{', truncated' if row.diff_truncated else ''}"
                )
        else:
            lines.append("(none)")
    lines += ["", "---", "_End of record. Append-only archive — this report is retained (no delete)."]
    return "\n".join(lines)


def summarize_project(
    db: Session,
    user: m.User,
    name: str,
    level: str,
    window: str = "1w",
    range_from: str | None = None,
    range_to: str | None = None,
) -> m.ProjectSummary:
    """Generate a level × window report over the project's in-window activity
    and archive it (append-only). Never a bare error: LLM down → template.

    Swarm v2 (R1c): a PRESET window (1h|1d|1w|1q) or a CUSTOM ISO range
    (range_from + range_to; window then stored as "custom" + both bounds).
    A preset and a custom range are mutually exclusive."""
    if level not in LEVELS:
        raise ServiceError(400, f"unknown level: {level!r} (allowed: {', '.join(LEVELS)})")
    r_from, r_to = _parse_range(range_from, range_to)
    if r_from is not None:
        scope_window = "custom"  # a custom range wins over the preset parameter
    else:
        if window not in WINDOW_HOURS:
            raise ServiceError(400, f"unknown window: {window!r} (allowed: {', '.join(WINDOW_HOURS)})")
        scope_window = window
    p = project_for_user(db, user, name)
    all_jobs = _folder_jobs(db, user, p)
    if r_from is not None:
        in_scope, total = _in_range(all_jobs, r_from, r_to)
        display = f"custom {r_from.isoformat()} -> {r_to.isoformat()}"
    else:
        in_scope, total = _in_window(all_jobs, scope_window)
        display = scope_window
    event_total = 0
    for j in in_scope:
        event_total += db.scalar(select(func.count(m.Event.id)).where(m.Event.job_id == j.id)) or 0

    if level == "ludicrous":
        markdown = _ludicrous_report(db, user, p, in_scope, total, event_total, display)
        model = "structured"
    else:
        prompt = _report_prompt(db, p, display, level, in_scope, total, event_total)
        text, model = llm.generate_text(prompt, system=SUMMARY_SYSTEM, max_tokens=LEVEL_MAX_TOKENS[level])
        markdown = text.strip() if text else _template_report(db, p, display, level, in_scope, total, event_total)
        if text is None:
            model = "template"

    s = m.ProjectSummary(
        project_id=p.id,
        level=level,
        window=scope_window,
        range_from=r_from,
        range_to=r_to,
        markdown=markdown,
        model=model,
        job_count=len(in_scope),
        event_count=event_total,
        created_by=user.username,
    )
    db.add(s)
    db.flush()
    return s


def list_summaries(db: Session, user: m.User, name: str, limit: int = 20) -> list[dict]:
    p = project_for_user(db, user, name)
    limit = min(max(int(limit), 1), 100)
    rows = db.scalars(
        select(m.ProjectSummary)
        .where(m.ProjectSummary.project_id == p.id)
        .order_by(m.ProjectSummary.created_at.desc(), m.ProjectSummary.id.desc())
        .limit(limit)
    ).all()
    return [_summary_meta(s) for s in rows]


def get_summary(db: Session, user: m.User, name: str, summary_id: str) -> dict:
    p = project_for_user(db, user, name)
    s = db.scalar(
        select(m.ProjectSummary).where(m.ProjectSummary.id == summary_id, m.ProjectSummary.project_id == p.id)
    )
    if s is None:
        raise NotFound("summary")
    return summary_view(s)
