"""Worklog/transcript importers (external work-log ingestion)."""

import os
import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from .worklog import WorklogError, derive_session_id, parse_worklog
from .transcripts import parse_transcript
from .schemas import AgentRegister, JobClose, JobCreate, JobFail, JobStatusUpdate
from .agents import register_agent
from .common import ServiceError
from .common import _now
from .jobs import _append_event
from .jobs import complete_job
from .jobs import create_job
from .jobs import fail_job
from .jobs import update_status

WORKLOG_STATUSES = ("active", "paused", "completed", "failed")  # 'handoff' needs a snapshot — dashboard-only

def _worklog_task(content: str, source_file: str) -> str:
    """Job task for an imported session: frontmatter `task` wins (handled by the
caller); fall back to the first level-1 heading in the body, then the file stem."""
    m = re.search(r"^\s{0,3}#\s+(?P<t>.+)$", content, flags=re.M)
    if m and m.group("t").strip():
        return m.group("t").strip()
    stem = os.path.basename((source_file or "").strip()).rsplit(".", 1)[0].strip()
    return stem or "Imported work-log session"

def _existing_worklog_job(db: Session, user: m.User, session_id: str) -> m.Job | None:
    """A re-import must land on the same job. Identity = meta.worklog_session;
    a Python-side scan is deliberate (import-time op, not a hot path) so this
    stays portable across SQLite and Postgres without JSON-path dialects."""
    for j in db.scalars(select(m.Job).where(m.Job.user_id == user.id)).all():
        if (j.meta or {}).get("worklog_session") == session_id:
            return j
    return None

def import_worklog(db: Session, user: m.User, content: str, source_file: str = "") -> dict:
    """P3 (docs/session-capture.md): normalize an MD work-log file into jobs + append-only
    events — the no-MCP path for clients that can write files but not call tools."""
    try:
        log = parse_worklog(content)
    except WorklogError as e:
        raise ServiceError(400, f"bad work log — {e}") from None
    return _ingest_entries(db, user, log.frontmatter, list(log.entries), source_file, raw=content)

def import_transcript(db: Session, user: m.User, format_: str, content: str, source_file: str = "") -> dict:
    """P5 (docs/session-capture.md): normalize a native client export (Claude Code JSONL
    today; registry in core/transcripts.py) into the same jobs + append-only events.
    The parser is just an adapter — everything after it is the shared ingestion core,
    so MD work logs and transcripts keep one idempotency/identity/lifecycle story."""
    try:
        log = parse_transcript(format_, content)
    except WorklogError as e:
        raise ServiceError(400, f"bad {format_} transcript — {e}") from None
    return _ingest_entries(db, user, log.frontmatter, list(log.entries), source_file, raw=content)

def _ingest_entries(
    db: Session,
    user: m.User,
    fm: dict[str, str],
    entries: list,
    source_file: str = "",
    *,
    raw: str = "",
) -> dict:
    """Shared ingestion core for P3 (MD work logs) and P5 (transcript imports).

    - One job per file. Identity is frontmatter `session_id` (else a short hash of the
      reported file name) stored in meta.worklog_session, so re-imports resume the same
      job on any machine.
    - Idempotent per entry: every imported event carries its content hash in
      data.worklog_entry; already-present entries are skipped and new ones appended in
      file order. Existing events are never mutated (append-only truth).
    """
    try:
        session_id = derive_session_id(fm.get("session_id"), source_file)
    except WorklogError as e:
        raise ServiceError(400, f"bad work log — {e}") from None

    client = (fm.get("client") or "").strip()
    if not client:
        raise ServiceError(400, "work-log frontmatter needs 'client' (the agent name on the dashboard)")

    status = (fm.get("status") or "active").strip().lower()
    if status not in WORKLOG_STATUSES:
        raise ServiceError(400, f"work-log 'status' must be one of {list(WORKLOG_STATUSES)} (got '{status}')")

    job = _existing_worklog_job(db, user, session_id)
    created = job is None
    if created:
        agent = register_agent(
            db,
            user,
            AgentRegister(
                name=client,
                provider=((fm.get("provider") or "custom").strip()[:32]) or "custom",
                model=(fm.get("model") or "")[:128],
            ),
        )
        task = (fm.get("task") or "").strip() or _worklog_task(raw, source_file)
        job = create_job(
            db,
            user,
            JobCreate(
                agent_id=agent.id,
                task=task,
                repo=(fm.get("repo") or "")[:255],
                branch=(fm.get("branch") or "")[:255],
                work_type=(fm.get("work_type") or "").strip(),
                project=(fm.get("project") or "").strip(),
            ),
        )

    # Entry diffing: hashes already on the job's timeline (or earlier in this batch)
    # are skipped; everything else appends, in file order.
    seen = {
        d["worklog_entry"]
        for e_ in db.scalars(select(m.Event).where(m.Event.job_id == job.id))
        if isinstance((d := (e_.data or {})).get("worklog_entry"), str)
    }
    planned: list = []  # new entries, in file order
    imported = skipped_existing = skipped_empty = 0
    for entry in entries:
        if not entry.text:
            skipped_empty += 1
            continue
        if entry.hash in seen:
            skipped_existing += 1
            continue
        planned.append(entry)
        seen.add(entry.hash)
        imported += 1

    if imported and job.status in ("completed", "failed"):
        raise ServiceError(
            409,
            f"work-log job is {job.status} — {imported} new entr{'y' if imported == 1 else 'ies'} not imported; "
            "remove the added lines or start a fresh session file",
        )

    for entry in planned:
        data = dict(entry.data or {})   # format extras (e.g. transcript tool args)
        data["worklog_entry"] = entry.hash
        if entry.role:
            data["role"] = entry.role  # P2 message-mirror semantics (fingerprint-safe)
        if entry.ts is not None:
            data["worklog_ts"] = entry.ts.isoformat(timespec="seconds")  # client-claimed time; event `at` = import time
        _append_event(db, job, entry.event_type, entry.text, data)

    # Status transitions: the file expresses intent, but a user-closed job is never
    # re-opened by an importer (lifecycle stays append-only + dashboard-owned).
    if job.status not in ("completed", "failed"):
        if status == "paused":
            update_status(db, user, job.id, JobStatusUpdate(status="paused"))
        elif status == "completed":
            complete_job(db, user, JobClose(job_id=job.id))
        elif status == "failed":
            fail_job(db, user, JobFail(job_id=job.id, reason=""))

    # Provenance stamp (first import wins for identity fields; the file pointer and
    # last-import time track the freshest copy).
    meta = dict(job.meta or {})
    meta["worklog_session"] = session_id
    if source_file.strip():
        meta["worklog_file"] = source_file.strip()[:512]
    meta["worklog_imported_at"] = _now().isoformat(timespec="seconds")
    job.meta = meta
    db.flush()

    return {
        "session_id": session_id,
        "job_id": job.id,
        "created_job": created,
        "entries_in_file": len(entries),
        "imported_events": imported,
        "skipped_existing": skipped_existing,
        "skipped_empty": skipped_empty,
        "status": job.status,
    }
