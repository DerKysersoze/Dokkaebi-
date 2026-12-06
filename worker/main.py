"""Dokkaebi worker — consumes the durable work queue (worker_queue table).

v1 work kinds:
- digest: upgrade the template summary of a job using the LLM fallback chain
  (openai → anthropic → ollama per DOKKAEBI_DIGEST_CHAIN). If no model is
  reachable, the template digest stays — the board always has something.
- embed: compute the event's vector (openai → ollama → local-hash chain) and
  store it on the event row; powers the semantic layer of search and query.ask.

The queue is a table so this works on Postgres or SQLite and on any host;
swap in a Redis Streams implementation of the same claim/mark API when you
outgrow it.
"""

import logging
import time
from datetime import datetime, timezone

from sqlalchemy import select

from core import embeddings
from core import llm
from core import service  # noqa: F401  (re-exported for future kinds)
from core import models as m
from core.config import settings
from core.db import SessionLocal

log = logging.getLogger("dokkaebi.worker")


def _claim() -> int | None:
    with SessionLocal() as db:
        row_id = db.scalar(
            select(m.WorkerJob.id).where(m.WorkerJob.status == "pending").order_by(m.WorkerJob.id).limit(1)
        )
        if row_id is None:
            return None
        db.execute(
            m.WorkerJob.__table__.update()
            .where(m.WorkerJob.id == row_id, m.WorkerJob.status == "pending")
            .values(status="processing")
        )
        db.commit()
        return int(row_id)


def _digest(payload: dict) -> str:
    with SessionLocal() as db:
        job = db.get(m.Job, payload.get("job_id", ""))
        if job is None:
            return "job gone"
        events = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq)))
        prompt = llm.build_digest_prompt(job, events)
        # Two-tier resolution (docs/mockups/admin-area/README.md): the workspace's
        # digest pref becomes hop one; the deployment chain fills in as fallback.
        from core import settings as st
        chain = st.digest_chain_entries(db, job.user_id)

    digest, used = llm.generate_digest(prompt, chain=chain)
    if digest is None:
        return "template (no model reachable)"

    with SessionLocal() as db:
        head = db.get(m.Summary, payload.get("summary_id", ""))
        if head is None:
            head = m.Summary(job_id=payload["job_id"], scope=payload.get("scope", "final"))
            db.add(head)
        head.headline = str(digest["headline"])[:300]
        head.details = digest
        head.model = used
        db.commit()
    return used


def _embed(payload: dict) -> str:
    # Batch payloads carry a list of event ids (one queue row per batch, coalesced at
    # enqueue time in core/service.py::_enqueue_embed); legacy rows carried a single id.
    event_ids = payload.get("event_ids") or ([payload["event_id"]] if payload.get("event_id") else [])
    with SessionLocal() as db:
        used = "none"
        for event_id in event_ids:
            event = db.get(m.Event, int(event_id))
            if event is None:
                continue  # event gone — skip it, don't fail the whole batch
            if event.embedding:
                continue  # already embedded — skip it
            vec, used = embeddings.embed(event.text or "")
            event.embedding = vec
            event.embedded_by = used
        db.commit()
    return f"embedded {len(event_ids)} event(s) via {used}" if event_ids else "nothing to embed"


def process_one() -> bool:
    """Claim and finish one queued job. Returns False when the queue is empty.
    Exposed so tests (and scripts) can drain the queue in-process."""
    row_id = _claim()
    if row_id is None:
        return False
    try:
        with SessionLocal() as db:
            row = db.get(m.WorkerJob, row_id)
            kind = row.kind
            payload = row.payload or {}
        if kind == "digest":
            result = _digest(payload)
        elif kind == "embed":
            result = _embed(payload)
        else:
            result = f"unknown kind '{kind}'"
        with SessionLocal() as db:
            row = db.get(m.WorkerJob, row_id)
            row.status = "done"
            row.result = {"result": result}
            row.processed_at = datetime.now(timezone.utc)
            db.commit()
        log.info("worker job %s done: %s", row_id, result)
    except Exception:
        log.exception("worker job %s failed", row_id)
        with SessionLocal() as db:
            row = db.get(m.WorkerJob, row_id)
            if row is not None:
                row.status = "failed"
                row.result = {"error": "see worker logs"}
                db.commit()
    return True


def _reap_sessions() -> None:
    """Close long-lived MCP sessions that went idle (safety net for HTTP
    transports; stdio sessions already close at process exit). The threshold is
    a deployment setting (admin console) — resolved live, env default 900s."""
    try:
        with SessionLocal() as db:
            from core import settings as st
            n = service.reap_stale_mcp_sessions(db, max_idle_seconds=st.reaper_idle_seconds(db))
            db.commit()
        if n:
            log.info("closed %d stale MCP session(s)", n)
    except Exception:
        log.exception("session reaper failed")


def _reap_tokens() -> None:
    """Purge token rows past their `expires_at` — now ONLY agent + view_as
    rows carry an expiry (session + mcp tokens are NON-EXPIRING, 2026-11-29,
    docs/auth-redesign-plan.md §5.6). Cleanup only — expiry is enforced at
    auth time (core/auth_users.authenticate), so this outage-safe path can
    never keep a dead token alive."""
    try:
        with SessionLocal() as db:
            n = service.reap_expired_tokens(db)
            db.commit()
        if n:
            log.info("purged %d expired token(s)", n)
    except Exception:
        log.exception("token reaper failed")


def _reap_report_requests() -> None:
    """Stall report-feed requests that went stale — no agent activity past
    the threshold (1 h, core/reporting.STALE_THRESHOLD_SECONDS) — and fail
    their still-open producing jobs (core/reporting.reap_stalled_requests).
    The threshold is a v1 constant on purpose — not a deployment setting
    (minimal surface)."""
    try:
        with SessionLocal() as db:
            n = service.reap_stalled_requests(db)
            db.commit()
        if n:
            log.info("stalled %d report request(s)", n)
    except Exception:
        log.exception("report-request reaper failed")


def _reap_trashed_chats() -> None:
    """Purge harness chats the user trashed more than 30 days ago (the locked
    mockup's auto-delete, core/harness.TRASH_TTL_SECONDS) — the same worker
    reaper idiom as the sessions / tokens / report requests above. The job
    row goes; its events cascade."""
    try:
        with SessionLocal() as db:
            n = service.reap_trashed_chats(db)
            db.commit()
        if n:
            log.info("purged %d trashed harness chat(s) past their 30-day TTL", n)
    except Exception:
        log.exception("trashed-chat reaper failed")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    log.info("worker started (poll every %.2fs, digest chain: %s)", settings.worker_poll_seconds, settings.digest_chain)
    while True:
        if not process_one():
            _reap_sessions()
            _reap_tokens()
            _reap_report_requests()
            _reap_trashed_chats()
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
