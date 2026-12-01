"""Full-text + semantic search over events."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from .schemas import SearchParams
from .agents import _agent_for_user
from .common import ServiceError
from .common import SURFACE_WORK
from .jobs import _job_for_user
from .views import _event_view

def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

def _row_dict(event, job, agent, owner, match: str, score: float | None) -> dict:
    return {
        "event": _event_view(event),
        "job_id": job.id,
        "job_task": job.task[:120],
        "job_status": job.status,
        "agent": agent.name,
        "provider": agent.provider,
        "model": agent.model,
        "user": owner.username,
        "match": match,
        "score": score,
    }

def search(db: Session, user: m.User, p: SearchParams) -> list[dict]:
    """Two engines, one result list: full-text (portable) + semantic (embeddings,
    cosine in-process; works on Postgres and SQLite)."""
    from . import embeddings as emb

    term = p.query.strip()
    if not term:
        raise ServiceError(400, "query required")
    limit = min(max(p.limit, 1), 200)

    def _scoped(q):
        if p.job_id:
            _job_for_user(db, p.job_id, user)
            q = q.where(m.Event.job_id == p.job_id)
        if p.agent_id:
            _agent_for_user(db, p.agent_id, user)
            q = q.where(m.Job.agent_id == p.agent_id)
        if p.type:
            q = q.where(m.Event.type == p.type)
        return q

    base = (
        select(m.Event, m.Job, m.Agent, m.User)
        .join(m.Job, m.Job.id == m.Event.job_id)
        .join(m.Agent, m.Agent.id == m.Job.agent_id)
        .join(m.User, m.User.id == m.Job.user_id)
        # surface filter = the same single rule as the board listings
        # (docs/reporting-area-plan.md §3): reporting-surface jobs stay out of
        # search-based discovery (REST /search AND the agent's context_search —
        # they are not filed as work). They remain fully reachable BY ID:
        # GET /jobs/{id}, job_log, context_get, the reporting feed's
        # producing_job_id.
        .where(m.Job.user_id == user.id, m.Job.surface == SURFACE_WORK)
    )

    text_hits = [
        _row_dict(e, j, a, u, "text", None)
        for e, j, a, u in db.execute(_scoped(base).where(m.Event.text.ilike(f"%{_like_escape(term)}%")).order_by(m.Event.id.desc()).limit(limit)).all()
    ]

    semantic_hits: list[dict] = []
    try:
        qvec, _used = emb.embed(term)
        # Only load rows that actually have a vector — freshly logged events are the
        # common case and carry no embedding yet (embedding is async via the worker), so
        # filtering here keeps the candidate set to embedded events instead of 2,000 rows.
        cand = db.execute(_scoped(base).where(m.Event.embedding.isnot(None)).order_by(m.Event.id.desc()).limit(2000)).all()
        scored = [(emb.cosine(qvec, e.embedding), e, j, a, u) for e, j, a, u in cand if e.embedding]
        scored.sort(key=lambda t: -t[0])
        for s, e, j, a, u in scored[:limit]:
            semantic_hits.append(_row_dict(e, j, a, u, "semantic", round(s, 3)))
    except Exception:
        semantic_hits = []  # lexical results still stand

    seen: set[tuple[str, int]] = set()
    merged: list[dict] = []
    for r in semantic_hits + text_hits:
        key = (r["job_id"], r["event"]["seq"])
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)
    return merged[: limit * 2]

def ask(db: Session, user: m.User, question: str) -> dict:
    """Natural-language question over the work log. Model-synthesized when a
    provider is reachable; ranked evidence with citations otherwise."""
    from . import llm

    question = question.strip()
    if not question:
        raise ServiceError(400, "question required")
    found = search(db, user, SearchParams(query=question, limit=8))
    if not found:
        return {"answer": f"No work matches '{question}' yet — log some work first (job_log).", "model": "none", "sources": []}

    lines = [
        f"({r['user']}/{r['agent']} | job={r['job_id']} | {r['job_status']} | seq={r['event']['seq']}) {r['event']['text']}"
        for r in found
    ]
    answer, used = llm.answer_question("QUESTION: " + question + "\nEVIDENCE:\n" + "\n".join(lines))
    if answer is None:
        answer = (
            "No model reachable — best matches from your work log:\n\n"
            + "\n".join(f"- ({r['agent']}) {r['event']['text']}" for r in found[:5])
        )
        used = "offline-fallback"
    sources = [
        {"job_id": r["job_id"], "user": r["user"], "agent": r["agent"], "seq": r["event"]["seq"], "text": r["event"]["text"][:160]}
        for r in found[:8]
    ]
    return {"answer": answer, "model": used, "sources": sources}
