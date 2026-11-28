"""Gateway job logging domain (P4 proxy call recording)."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from . import gateway as gtw
from .worklog import entry_hash
from .schemas import AgentRegister, JobCreate
from .agents import register_agent
from .common import ServiceError
from .jobs import _append_event
from .jobs import _job_for_user
from .jobs import create_job

GATEWAY_AGENT_NAME = "llm-gateway"  # fixed agent owning headerless inference sessions

def _gateway_session_key(upstream_base: str, model: str) -> str:
    from urllib.parse import urlsplit

    host = urlsplit(upstream_base).netloc or (upstream_base.rstrip("/")[:80] or "unknown")
    return f"gw|{host}|{(model or '').strip()[:128]}"

def _existing_gateway_job(db: Session, user: m.User, key: str) -> m.Job | None:
    """Same Python-side scan as P3's worklog lookup (import/call-time op, not a
    hot path; portable across SQLite and Postgres without JSON-path dialects)."""
    for j in db.scalars(select(m.Job).where(m.Job.user_id == user.id)).all():
        if (j.meta or {}).get("gateway_session") == key:
            return j
    return None

def gateway_resolve_job(
    db: Session,
    user: m.User,
    job_id_header: str | None,
    upstream_base: str,
    model: str = "",
    first_user_text: str = "",
) -> m.Job:
    """Resolve the job a proxied LLM call will be logged on — BEFORE any network
    traffic, so failures are loud (401/409) instead of silently unlogged.

    - `X-DokkaebI-Job` names one of the caller's jobs; closed jobs refuse new
      inference traffic up front (lifecycle stays append-only + dashboard-owned).
    - Without it: find-or-create a stable per-(upstream-host, model) session job,
      so repeated headerless calls resume the same way re-imports do. A closed
      session's identity is never reused — the next slot (`#2`, `#3`, ...) takes
      over and old records stay auditable."""
    header = (job_id_header or "").strip()
    if header:
        job = _job_for_user(db, header, user)
        if job.status in ("completed", "failed"):
            raise ServiceError(409, f"job is {job.status} — start a fresh job for new inference traffic")
        return job

    model_ = (model or "").strip()[:128]
    base_key = _gateway_session_key(upstream_base, model_)
    n = 1
    while True:
        key = base_key if n == 1 else f"{base_key}#{n}"
        existing = _existing_gateway_job(db, user, key)
        if existing is None or existing.status not in ("completed", "failed"):
            break
        n += 1
    if existing is not None:
        return existing

    agent = register_agent(
        db,
        user,
        AgentRegister(name=GATEWAY_AGENT_NAME, provider="custom", model=model_),
    )
    hint = (first_user_text or "").strip().replace("\n", " ")[:100]
    job = create_job(
        db,
        user,
        JobCreate(agent_id=agent.id, task=hint or f"Inference session → {model_ or 'unknown model'}"),
    )
    meta = dict(job.meta or {})
    meta["gateway_session"] = base_key if n == 1 else f"{base_key}#{n}"
    job.meta = meta
    return job

def gateway_log_call(
    db: Session,
    user: m.User,
    job_id: str,
    *,
    model: str = "",
    upstream: str = "",
    request_body: dict | None = None,
    response_text: str | None = None,
    tool_calls: list[dict] | None = None,
    usage: dict | None = None,
    duration_ms: int = 0,
) -> dict:
    """Record ONE proxied LLM call on the job (docs/session-capture.md P4).

    Called after the caller already has the upstream answer — observation must
    never lose data it could keep, so everything is written in one transaction:

    - conversation turns → `message` mirrors, idempotent via entry_hash
      (`data.gateway_turn`) — resending history across API calls can never
      duplicate a mirror, and MD-imported mirrors of identical text dedupe too;
    - tool calls (request history + this response's own) → `tool_call` events
      with their argument payloads, deduped by name + canonical args;
    - one `progress` event per round-trip carrying the exact usage numbers;
    - job token counters += actual prompt/completion tokens (+ cost when the
      provider reports it) — ground truth for local inference (fixes #7).
    """
    job = _job_for_user(db, job_id, user)
    if job.status in ("completed", "failed"):
        return {"job_id": job.id, "events": 0, "skipped": True}  # raced close — keep the record, drop the append

    rows = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id)))
    seen = {
        d["gateway_turn"]
        for e_ in rows
        if isinstance((d := (e_.data or {})).get("gateway_turn"), str)
    }
    call_n = sum(1 for e_ in rows if isinstance((e_.data or {}).get("gateway_call"), int)) + 1

    planned: list[tuple[str, str, dict]] = []

    def _mirror(role: str, text_: str) -> None:
        h = entry_hash("message", role, text_)
        if h in seen:
            return
        seen.add(h)
        planned.append(("message", text_, {"gateway_turn": h, "role": role}))

    body_msgs = (request_body or {}).get("messages")
    for role, text_ in gtw.extract_turns(body_msgs):
        _mirror(role, text_)
    # Assistant tool calls already in the resent history (in order), then this call's own.
    tc_candidates: list[dict] = []
    if isinstance(body_msgs, list):
        for m_ in body_msgs:
            if isinstance(m_, dict) and m_.get("role") == "assistant":
                tc_candidates.extend(gtw.extract_tool_calls(m_))
    tc_candidates.extend(tool_calls or [])
    for tc in tc_candidates:
        name = str((tc or {}).get("name") or "").strip()
        if not name:
            continue  # unnameable fragment — nothing stable to record
        canon = gtw.canonical_args(tc.get("arguments"))
        h = entry_hash("tool_call", "", name, salt=canon)
        if h in seen:
            continue
        seen.add(h)
        data: dict = {"gateway_turn": h, "tool": name}
        args_out, truncated = gtw.truncate_args(canon) if canon else ("", False)
        if args_out:
            data["arguments"] = args_out
        if truncated:
            data["truncated"] = True
        planned.append(("tool_call", f"Tool call · {name}", data))
    # This response's assistant turn (a resend may already hold it — the hash decides).
    resp_text = (response_text or "").strip()
    if resp_text:
        _mirror("assistant", resp_text)

    u = gtw.usage_counts(usage)
    if u is not None:
        job.tokens_in = int(job.tokens_in or 0) + u["prompt"]
        job.tokens_out = int(job.tokens_out or 0) + u["completion"]
        if "cost_usd" in u:
            job.cost_usd = float(job.cost_usd or 0) + u["cost_usd"]

    line = [f"LLM call · {model or 'unknown model'}"]
    data = {
        "gateway_call": call_n,
        "model": (model or "")[:128],
        "upstream": (upstream or "")[:200],
        "duration_ms": int(duration_ms or 0),
    }
    if u is not None:
        line.append(f"{u['prompt']} in / {u['completion']} out tokens")
        data["prompt_tokens"] = u["prompt"]
        data["completion_tokens"] = u["completion"]
        data["total_tokens"] = u["total"]
        if "cost_usd" in u:
            data["cost_usd"] = u["cost_usd"]
    else:
        line.append("usage not reported by upstream")
    line.append(f"{int(duration_ms or 0)} ms")
    planned.append(("progress", " · ".join(line), data))

    for type_, text_, d in planned:
        _append_event(db, job, type_, text_, d)
    return {"job_id": job.id, "events": len(planned)}

def gateway_log_error(db: Session, user: m.User, job_id: str, *, upstream: str = "", detail: str) -> None:
    """The call itself failed (upstream 5xx / unreachable). One `error` event —
    the timeline stays honest about what happened to inference traffic."""
    try:
        job = _job_for_user(db, job_id, user)
    except ServiceError:
        return
    if job.status in ("completed", "failed"):
        return
    detail_ = (detail or "").strip().replace("\n", " ")[:300]
    _append_event(
        db,
        job,
        "error",
        f"Upstream inference failed · {(detail_) or 'no response'}",
        {"gateway_error": True, "upstream": (upstream or "")[:200]},
    )
