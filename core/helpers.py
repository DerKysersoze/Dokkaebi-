"""Internal read/write helpers shared across domains (queueing, diffs, digest builders)."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from . import workflows as wf
from .config import settings

def _latest_code_change(db: Session, job: m.Job) -> m.CodeChange | None:
    # version is the per-job sequence — created_at alone is ambiguous (second-resolution),
    # so two proposals in the same second could otherwise flip "latest" by UUID tie-break.
    return db.scalar(
        select(m.CodeChange)
        .where(m.CodeChange.job_id == job.id)
        .order_by(m.CodeChange.version.desc(), m.CodeChange.created_at.desc())
    )

def _enqueue(db: Session, kind: str, payload: dict) -> m.WorkerJob:
    job = m.WorkerJob(kind=kind, payload=payload)
    db.add(job)
    db.flush()
    return job

def _truncate_diff(diff: str) -> tuple[str, bool]:
    limit = settings.diff_inline_max
    if len(diff.encode("utf-8")) <= limit:
        return diff, False
    out: list[str] = []
    used = 0
    for ch in diff:
        b = len(ch.encode("utf-8"))
        if used + b > limit - 96:
            break
        out.append(ch)
        used += b
    return "".join(out) + f"\n... [dokkaebi] diff truncated at {limit} bytes ...", True

def _events_for_job(db: Session, job: m.Job, limit: int = 300) -> list[m.Event]:
    return list(db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq).limit(limit)))

def _template_digest(db: Session, job: m.Job) -> tuple[str, dict]:
    events = _events_for_job(db, job)
    decisions = [e.text for e in events if e.type == "decision"]
    progress = [e.text for e in events if e.type == "progress"]
    errors = [e.text for e in events if e.type == "error"]
    # headline: the last substantive event — conversation mirrors (P2) don't lead
    _non_msg = [e for e in reversed(events) if e.type != "message"]
    last = _non_msg[0] if _non_msg else None
    if job.status == "failed":
        headline = f"FAILED: {(errors[-1] if errors else 'job failed')[:120]}"
    else:
        headline = (last.text if last else job.task)[:140]
    details = {
        "done": progress[-5:],
        "in_progress": ([e.text for e in events if e.type in ("progress", "decision")][-3:]),
        "next": ["(refined by the digest worker when a model is available)"],
        "risks": errors[-3:],
        "open_questions": [],
    }
    # Workflow-aware fields, derived deterministically (no model needed): the
    # board card shows the kind of work, its shape, its facts and its outcome.
    change = _latest_code_change(db, job)
    card = wf.work_card(job.work_type, events, change is not None, None, job.status, job.fingerprint)
    details["work_type"] = card["work_type"]
    details["facts"] = {f["key"]: f["value"] for f in card["facts"]}
    details["outcome"] = card["outcome"]
    return headline, details

def _template_context_md(db: Session, job: m.Job, note: str) -> str:
    events = _events_for_job(db, job)
    decisions = [e.text for e in events if e.type == "decision"]
    progress = [e.text for e in events if e.type == "progress"]
    errors = [e.text for e in events if e.type == "error"]
    agent = db.get(m.Agent, job.agent_id)

    def _section(title: str, items: list[str], fallback: str) -> list[str]:
        lines = ["", f"## {title}"]
        lines += [f"- {t}" for t in items] if items else [f"- {fallback}"]
        return lines

    lines = [
        f"# Job Context — {job.task}",
        "",
        f"> Drafted by Dokkaebi from {len(events)} logged events "
        f"(agent: {agent.name if agent else '?'}). "
        "The next agent should read this, verify the attached diff, then continue and update this file.",
        "",
        "## Goal",
        job.task,
    ]
    lines += _section("Completed so far", progress[-10:], "(none logged yet)")
    lines += _section("Key decisions", decisions[-10:], "(none logged yet)")
    if errors:
        lines += _section("Known issues / blockers", errors[-5:], "(none)")
    lines += ["", "## Next steps for the next agent"]
    lines += [f"- {note}" if note.strip() else "- (derive from 'Completed so far' and the attached diff)"]
    if job.repo:
        lines += [
            "",
            "## Code state",
            f"- repo: {job.repo}" + (f" @ {job.branch}" if job.branch else "") + (f" (base {job.base_sha})" if job.base_sha else ""),
            "- see the attached diff for current changes",
        ]
    lines += ["", "## Handoff notes", note.strip() or "(none)"]
    return "\n".join(lines) + "\n"
