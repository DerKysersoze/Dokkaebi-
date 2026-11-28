"""Project-Swarm routes (docs/project-swarm.md).

Human-only by construction: none of these endpoints are exposed in the MCP
toolset (core/tools.py) — agents can log work inside a project, but only
humans set goals, manage sharing, and request reports."""
from fastapi import APIRouter, Depends

from core import schemas as s
from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


@router.post("/api/v1/projects", status_code=201)
def create_project(payload: s.ProjectCreate, user: AuthUser = Depends(user_dep)) -> dict:
    """Create a project (folder) with goal + work-type filter. The creator is
    pinned as `owner`. 409 if the name already exists in this workspace."""

    def run(db):
        p = service.create_project(db, user, payload.name, goal=payload.goal, work_type_allow=payload.work_type_allow, kind=payload.kind)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.get("/api/v1/projects")
def list_projects(user: AuthUser = Depends(user_dep)) -> dict:
    """All projects for this user (meta only, no markdown). Includes 0-job
    projects — /folders is jobs-derived and will not list those; the swarm
    canvas unions the two to know which circles to draw."""
    with SessionLocal() as db:
        return {"projects": service.list_projects(db, user)}


@router.patch("/api/v1/projects/{name}")
def patch_project(name: str, payload: s.ProjectUpdate, user: AuthUser = Depends(user_dep)) -> dict:
    """Update name (rename) and/or goal and/or work-type filter — only fields
    PRESENT in the body change. A goal change appends the previous one to
    goal_history; a rename appends to rename_history and cascades the
    assignment key (jobs.project + merged_into lineage) in one transaction."""

    def run(db):
        p = None
        if "goal" in payload.model_fields_set:
            p = service.set_goal(db, user, name, payload.goal)
        if "work_type_allow" in payload.model_fields_set:
            p = service.set_work_type_allow(db, user, name, payload.work_type_allow)
        if "name" in payload.model_fields_set:
            # rename runs LAST — the goal/allow lookups above use the old name
            p = service.rename_project(db, user, name, payload.name)
        if p is None:
            p = service.project_for_user(db, user, name)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.get("/api/v1/projects/{name}")
def get_project(name: str, user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return service.get_project(db, user, name)


@router.post("/api/v1/projects/{name}/members", status_code=201)
def add_member(name: str, payload: s.MemberAdd, user: AuthUser = Depends(user_dep)) -> dict:
    """Share the project with a user (v1 = pip marker, no cross-user access)."""

    def run(db):
        mm = service.add_member(db, user, name, payload.username)
        return service.member_view(mm)

    return _with_session(run, user=user)


@router.delete("/api/v1/projects/{name}/members/{username}", status_code=204)
def remove_member(name: str, username: str, user: AuthUser = Depends(user_dep)) -> None:
    """Remove a member. 403 if they are the pinned owner."""

    def run(db):
        service.remove_member(db, user, name, username)
        return None

    return _with_session(run, user=user)


@router.post("/api/v1/projects/{name}/summarize")
def summarize(name: str, payload: s.SummarizeRequest, user: AuthUser = Depends(user_dep)) -> dict:
    """Generate a level × window report over in-window activity and archive it.
    LLM levels fall back to a deterministic template when no model is
    reachable — the report is always produced and always retained."""

    def run(db):
        row = service.summarize_project(
            db, user, name, payload.level, payload.window,
            range_from=payload.range_from, range_to=payload.range_to,
        )
        return service.summary_view(row)

    return _with_session(run, user=user)


@router.get("/api/v1/projects/{name}/summaries")
def list_summaries(name: str, limit: int = 20, user: AuthUser = Depends(user_dep)) -> dict:
    """The report archive (newest first, meta only — no markdown)."""
    with SessionLocal() as db:
        return {"summaries": service.list_summaries(db, user, name, limit=limit)}


@router.get("/api/v1/projects/{name}/summaries/{summary_id}")
def get_summary(name: str, summary_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """One archived report, full markdown."""
    with SessionLocal() as db:
        return service.get_summary(db, user, name, summary_id)


# ---------------------------------------------------------------- swarm v2 board state (docs/swarm-v2.md)
# All human-only: none of these endpoints are exposed in the MCP toolset.

@router.post("/api/v1/projects/{name}/archive")
def archive_project(name: str, payload: s.ArchiveRequest = s.ArchiveRequest(), user: AuthUser = Depends(user_dep)) -> dict:
    """Active -> archived (v2). Optional `merged_into` records merge lineage —
    same-kind, active-board target only (project->project, mutual->mutual; Q2).
    Jobs stay filed where they are; goal/history/members/reports preserved."""

    def run(db):
        p = service.archive_project(db, user, name, merged_into=payload.merged_into)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.post("/api/v1/projects/{name}/unarchive")
def unarchive_project(name: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Archived -> active (v2). The merged-into lineage record stays (audit);
    the circle's next merge supersedes it (Q6)."""

    def run(db):
        p = service.unarchive_project(db, user, name)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.post("/api/v1/projects/{name}/deliver")
def deliver_project(name: str, user: AuthUser = Depends(user_dep)) -> dict:
    """Active -> delivered (v2, HUMAN-ONLY — projects only, Q3). Delivered is
    the LOCKED record state: read-only (reports + details), never a merge
    target, no job moves in. Shared bucket jobs are COPIED IN (snapshot with
    swarm_v2 provenance); the originals stay in their buckets."""

    def run(db):
        p = service.deliver_project(db, user, name)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.post("/api/v1/projects/{name}/restore")
def restore_project(name: str, payload: s.RestoreRequest, user: AuthUser = Depends(user_dep)) -> dict:
    """Delivered -> active (v2, HUMAN-ONLY). A REASON IS REQUIRED (min 5 chars)
    — recorded with who/when for accountability. Reverts the delivery snapshot:
    copies removed, the originals' ⇌ links re-established."""

    def run(db):
        p = service.restore_project(db, user, name, payload.reason)
        return service.project_view(db, user, p)

    return _with_session(run, user=user)


@router.delete("/api/v1/projects/{name}")
def delete_project(name: str, user: AuthUser = Depends(user_dep)) -> dict:
    """HARD DELETE from Dokkaebi (v2 — offered on the Archived board; the
    archived state is the safety gate, 409 otherwise). CANNOT BE UNDONE. The
    work is kept: job cards return to the unsorted tray; shared links pointing
    at the circle are removed; its archived reports are removed."""

    def run(db):
        service.delete_project(db, user, name)
        return {"deleted": name}

    return _with_session(run, user=user)
