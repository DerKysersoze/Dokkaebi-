"""AI harness loop (docs/ai-harness-plan.md §5 Phase 2) — the in-product chat.

A chat is a surface-scoped job (`surface="chat"`, hidden from the work board by
the same single filter point as the reporting surface) — no conversation table:
turns are idempotent `message` mirrors, each round-trip's tool calls, tool
results and exact token usage are events on the job, and the conversation
history is RECONSTRUCTED from that log before every model call (LLM APIs are
stateless; event log = truth — the P4 gateway's philosophy, docs/session-capture.md).

Read-only tools only (locked decision, plan §8): the model can INSPECT the
work log (list jobs, open a job, search events) but never write it — the
prompt-injection blast radius from untrusted log content stays zero.

Stable identity (the P4 gateway-session pattern, core/inference.py): the
client's `chat_key` maps to `meta.harness_chat = "chat|<key>"`; a CLOSED
(completed/failed) or TRASHED chat refuses new turns with 409 — the lifecycle
stays append-only + dashboard-owned, and the record stays auditable.
"""

import asyncio
import json
import math
import re
import time
import uuid
from datetime import datetime, timezone
from typing import AsyncIterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from . import gateway as gtw
from . import llm
from . import search as search_svc
from . import projects as projects_svc
from . import views
from . import jobs as jobs_svc
from .agents import register_agent
from .common import ServiceError, NotFound, SURFACE_CHAT, _now
from .config import settings
from .db import SessionLocal
from .schemas import AgentRegister, JobCreate, SearchParams
from .settings import admin_value, user_value
from .worklog import entry_hash

HARNESS_AGENT_NAME = "ai-harness"  # fixed agent owning chat jobs (like GATEWAY_AGENT_NAME)
MAX_TOOL_ROUNDS = 5  # bounded tool loop (plan §5 Phase 2) — no unbounded agent runs
TRASH_TTL_SECONDS = 30 * 86_400  # locked mockup: trash auto-deletes after 30 days
TOOL_RESULT_LIMIT = 20_000  # bound one tool result fed back to the model (and logged)
MESSAGE_MAX = 8_000  # one user message (PoC)
# (max tokens: settings.harness_max_tokens — reasoning models burn the completion
#  budget on reasoning_content before the visible answer; see core/config.py)

CHAT_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Seeded from llm.ANSWER_SYSTEM (the query-assistant voice) + the harness scope:
# the model works over the work log via its read-only tools, cites for the UI's
# deep links, and is honest about gaps — locked design (plan §3.4, mockup chips).
SYSTEM_PROMPT = (
    "You are Dokkaebi's in-product assistant over the user's AI agent work log. "
    "Use the read-only tools to gather evidence: harness_jobs lists recent work, "
    "harness_project opens one project with every card in it, harness_job opens one job's "
    "story, harness_search searches the event log. "
    "Answer general questions from your own knowledge. ALWAYS answer in your own words as prose — never reply with raw tool output, "
    "JSON or copied tool lines. For 'what was done on project X': call harness_project, then "
    "give a brief — one line per work card (task, state, outcome) plus the overall picture; "
    "a brief may run longer than a normal answer. Keep other answers concise (<=120 words). "
    "Cite jobs inline as job·<id> — the job's id, e.g. job·10535bae — so the UI can deep-link them. "
    "If the evidence is insufficient, say exactly what is missing. "
    "You can only READ — you never create, modify or delete anything."
)

# The 4 read-only tools (plan §3.4 + the harness_project addendum) — OpenAI wire
# shape; the anthropic path is converted in core/llm._tools_anthropic.
HARNESS_TOOLS = [
    {"type": "function", "function": {
        "name": "harness_jobs",
        "description": "List recent work-board jobs (task, status, agent, updated). Newest first.",
        "parameters": {"type": "object", "properties": {
            "status": {"type": "string", "description": "Filter: active|paused|handoff|completed|failed (optional)"}}}}},
    {"type": "function", "function": {
        "name": "harness_job",
        "description": "Open one job: its view plus the most recent events (the job's story).",
        "parameters": {"type": "object", "properties": {
            "job_id": {"type": "string", "description": "The job id (from harness_jobs)"}},
            "required": ["job_id"]}}},
    {"type": "function", "function": {
        "name": "harness_project",
        "description": "Open one project: its meta (kind, goal, board state) + every work card in it "
                       "(task, status, headline, last event, updated). Use for 'what was done on project X'.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "The project name (case-insensitive; see the project/folder fields of harness_jobs)"}},
        "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "harness_search",
        "description": "Full-text + semantic search over work-log events (cross-job).",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "The search text"}},
            "required": ["query"]}}},
]

# ---------------------------------------------------------------- identity

def chat_key_for(raw: str | None) -> str:
    """Validate (or generate) the client's stable chat key — the identity the
    chat job is filed under. One chat = one key = one job (find-or-create)."""
    k = (raw or "").strip()
    if k:
        if not CHAT_KEY_RE.fullmatch(k):
            raise ServiceError(400, "chat_key must be 1-64 chars of [A-Za-z0-9_-] (or omit it to get one)")
        return k
    return "c-" + uuid.uuid4().hex[:16]


def _chat_job_for_key(db: Session, user, key: str) -> m.Job | None:
    """Same Python-side scan as the gateway's session lookup (core/inference.py) —
    portable across SQLite and Postgres without JSON-path dialects."""
    for j in db.scalars(select(m.Job).where(m.Job.user_id == user.id, m.Job.surface == SURFACE_CHAT)).all():
        if (j.meta or {}).get("harness_chat") == key:
            return j
    return None


def _pin_chat_model(job: m.Job, model_hint: str | None) -> None:
    """Per-chat model pick (plan §3.5: 'user picks per chat') — the LAST model
    the turn was sent with is pinned on the chat job's meta, so reopening the
    chat restores the picker. 'auto' is pinned too: it is the last pick."""
    if model_hint is None:
        return
    meta = dict(job.meta or {})
    if meta.get("harness_model") != model_hint:
        meta["harness_model"] = model_hint
        job.meta = meta


def _pin_chat_project(job: m.Job, project_hint: str | None) -> None:
    """Per-chat project attachment — the project a turn was sent with is pinned
    on the chat's meta ("" clears it), so the harness page restores it per chat.
    None = no change (the pin only moves when the client says so)."""
    if project_hint is None:
        return
    meta = dict(job.meta or {})
    if meta.get("harness_project") != project_hint:
        meta["harness_project"] = project_hint
        job.meta = meta


def harness_resolve_chat(db: Session, user, chat_key: str | None, first_message: str, model_hint: str | None = None, project_hint: str | None = None) -> tuple[m.Job, str]:
    """Resolve (find-or-create) the chat job BEFORE any network traffic, so
    failures are loud (400/409) instead of a half-streamed 200.

    - an existing chat answers the turn (archived chats may keep chatting —
      they are filed in the rail's collapsed group, not closed);
    - a CLOSED chat refuses new turns with 409 (lifecycle is append-only +
      dashboard-owned — start a new chat);
    - a TRASHED chat refuses new turns with 409 (restore it or start fresh).

    `model_hint` is the turn's model pick (an entry id, or "auto") — pinned on
    the chat's meta so the picker restores per chat (plan §3.5); `project_hint`
    is the turn's attached project ("" detaches) — same per-chat pinning."""
    key = "chat|" + chat_key_for(chat_key)
    existing = _chat_job_for_key(db, user, key)
    if existing is not None:
        if existing.status in ("completed", "failed"):
            raise ServiceError(409, f"chat is {existing.status} — start a new chat")
        if (existing.meta or {}).get("harness_trashed_at"):
            raise ServiceError(409, "chat is in the trash — restore it or start a new chat")
        _pin_chat_model(existing, model_hint)
        _pin_chat_project(existing, project_hint)
        return existing, key
    hint = (first_message or "").strip().replace("\n", " ")[:100]
    agent = register_agent(db, user, AgentRegister(name=HARNESS_AGENT_NAME, provider="custom", model="harness"))
    job = jobs_svc.create_job(
        db, user,
        JobCreate(agent_id=agent.id, task=hint or "Harness chat", work_type="support",
                  tags=["harness", "ai-harness-poc"]),
    )
    job.surface = SURFACE_CHAT
    meta = dict(job.meta or {})
    meta["harness_chat"] = key
    job.meta = meta
    _pin_chat_model(job, model_hint)
    _pin_chat_project(job, project_hint)
    return job, key


def harness_mirror_user(db: Session, user, job: m.Job, text: str) -> bool:
    """Mirror the user's turn (idempotent — resending the same text never
    duplicates, the P2/entry_hash rule). Returns False when deduped."""
    rows = db.scalars(select(m.Event).where(m.Event.job_id == job.id))
    seen = {
        d["harness_turn"]
        for e_ in rows
        if isinstance((d := (e_.data or {})).get("harness_turn"), str)
    }
    h = entry_hash("message", "user", text)
    if h in seen:
        return False
    jobs_svc._append_event(db, job, "message", text, {"harness_turn": h, "role": "user"})
    return True


# ---------------------------------------------------------------- history

def reconstruct_history(db: Session, job: m.Job) -> list[dict]:
    """The conversation, back from the job's event log (OpenAI shape).

    `message` mirrors are the turns; the assistant's `tool_call` events + the
    tool-result `artifact` events reassemble the tool exchange exactly as the
    model saw it (assistant message with tool_calls, then the tool results).
    The model's context is rebuilt from the record — stateless APIs, and the
    log stays the single source of truth (re-sends re-send, never diverge)."""
    events = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq, m.Event.id)))
    msgs: list[dict] = []
    open_tc: dict | None = None  # the assistant message accumulating tool_calls
    for e in events:
        d = e.data or {}
        if e.type == "message" and d.get("role") in ("user", "assistant"):
            if open_tc is not None:
                msgs.append(open_tc)
                open_tc = None
            msgs.append({"role": d["role"], "content": e.text})
        elif e.type == "tool_call" and isinstance(d.get("harness_call_id"), str):
            tc = {
                "id": d["harness_call_id"], "type": "function",
                "function": {"name": str(d.get("tool") or "tool"), "arguments": d.get("arguments") or "{}"},
            }
            if open_tc is None:
                open_tc = {"role": "assistant", "content": None, "tool_calls": [tc]}
            else:
                open_tc.setdefault("tool_calls", []).append(tc)
        elif e.type == "artifact" and isinstance(d.get("harness_call_id"), str):
            if open_tc is not None:
                msgs.append(open_tc)
                open_tc = None
            msgs.append({"role": "tool", "tool_call_id": d["harness_call_id"], "content": d.get("result") or "(result omitted)"})
        # other event kinds (system/progress/error) are the record, not the conversation
    if open_tc is not None:
        msgs.append(open_tc)
    return msgs


# ---------------------------------------------------------------- read-only tools

def _tool_preview(name: str, result: dict) -> str:
    """The chip's one-line result — the mockup contract is a HUMAN summary
    ("12 events matched"), not raw JSON. The full result still goes to the
    model and the record; this is only the visible chip."""
    if not result.get("ok"):
        return str(result.get("error") or "failed")[:140]
    try:
        if name == "harness_jobs":
            jobs = result.get("jobs") or []
            by: dict = {}
            for j in jobs:
                by[j.get("status")] = by.get(j.get("status"), 0) + 1
            parts = ", ".join(f"{n} {s}" for s, n in sorted(by.items()))
            return f"{len(jobs)} jobs" + (f" · {parts}" if parts else "")
        if name == "harness_project":
            cards = result.get("cards_count")
            total = result.get("job_count")
            scope = f"{cards} of {total} cards" if isinstance(cards, int) and isinstance(total, int) and cards < total else f"{total} cards"
            return f"{result.get('name')} — {scope}"
        if name == "harness_job":
            return f"job {str(result.get('id') or '')[:8]} · {result.get('status')} · {len(result.get('events') or [])} events"
        if name == "harness_search":
            hits = result.get("hits") or []
            jobs_n = len({h.get("job_id") for h in hits if h.get("job_id")})
            return f"{len(hits)} hit{'s' if len(hits) != 1 else ''} across {jobs_n} job{'s' if jobs_n != 1 else ''}"
    except Exception:
        pass
    return json.dumps(result, default=str)[:120]


def _exec_tool_sync(user, name: str, args: dict) -> dict:
    """Execute ONE read-only harness tool (its own DB session — called from a
    worker thread). Always returns a dict: {"ok": bool, ...} — an error is
    DATA the model can reason about, not an exception that kills the round."""
    a = {k: v for k, v in (args or {}).items()}
    with SessionLocal() as db:
        try:
            if name == "harness_jobs":
                status = str(a.get("status") or "").strip() or None
                rows = views.list_jobs(db, user, status=status)
                jobs = [
                    {"id": r.get("id"), "task": (r.get("task") or "")[:120], "status": r.get("status"),
                     "work_type": r.get("work_type"),
                     "project": r.get("project"), "folder": r.get("folder"),
                     "agent": (r.get("agent") or {}).get("name") if isinstance(r.get("agent"), dict) else r.get("agent"),
                     "updated_at": r.get("updated_at")}
                    for r in rows[:10]
                ]
                return {"ok": True, "jobs": jobs, "count": len(jobs)}
            if name == "harness_job":
                job_id = str(a.get("job_id") or "").strip()
                if not job_id:
                    return {"ok": False, "error": "job_id required"}
                v = views.get_job(db, user, job_id, limit=40)
                events_all = v.get("events") or []
                events = [
                    {"seq": ev.get("seq"), "type": ev.get("type"), "text": (ev.get("text") or "")[:200]}
                    for ev in events_all[max(0, len(events_all) - 12):]
                ]
                return {"ok": True, "id": v.get("id"), "task": (v.get("task") or "")[:200],
                        "status": v.get("status"), "work_type": v.get("work_type"),
                        "tokens_in": v.get("tokens_in"), "tokens_out": v.get("tokens_out"),
                        "events": events}
            if name == "harness_project":
                pname = str(a.get("name") or "").strip()
                if not pname:
                    return {"ok": False, "error": "name required"}
                prows = projects_svc.list_projects(db, user)
                target = next((p for p in prows if (p.get("name") or "").strip().lower() == pname.lower()), None)
                if target is None:
                    avail = ", ".join(p["name"] for p in prows[:20]) or "none"
                    return {"ok": False, "error": f"project '{pname}' not found — available: {avail}",
                            "hint": "the name is case-insensitive; see the project/folder fields of harness_jobs"}
                cards_rows = views.list_jobs(db, user, folder=target["name"], limit=settings.harness_project_card_limit)
                cards = [
                    {"id": r.get("id"), "task": (r.get("task") or "")[:160], "status": r.get("status"),
                     "work_type": r.get("work_type"),
                     "headline": (r.get("headline") or "")[:240] or None,
                     "last_event": ((r.get("last_event") or {}).get("text") or "")[:160] or None,
                     "updated_at": r.get("updated_at")}
                    for r in cards_rows
                ]
                result: dict = {"ok": True,
                               "name": target["name"], "kind": target.get("kind"), "goal": target.get("goal"),
                               "archived": target.get("archived"), "delivered": target.get("delivered"),
                               "job_count": target.get("job_count"),
                               "cards": cards, "cards_count": len(cards)}
                total = target.get("job_count")
                if isinstance(total, int) and total > len(cards):
                    # honest truncation — the model can say so in the brief, and the
                    # cap is tunable (DOKKAEBI_HARNESS_PROJECT_CARD_LIMIT)
                    result["note"] = (
                        f"showing the newest {len(cards)} of {total} cards — "
                        "raise DOKKAEBI_HARNESS_PROJECT_CARD_LIMIT to see more"
                    )
                return result
            if name == "harness_search":
                query = str(a.get("query") or "").strip()
                if not query:
                    return {"ok": False, "error": "query required"}
                hits = search_svc.search(db, user, SearchParams(query=query[:500], limit=8))
                return {"ok": True, "hits": [
                    {"job_id": r.get("job_id"), "job_task": r.get("job_task"), "agent": r.get("agent"),
                     "match": r.get("match"), "seq": (r.get("event") or {}).get("seq"),
                     "text": ((r.get("event") or {}).get("text") or "")[:160]}
                    for r in hits
                ]}
            return {"ok": False, "error": f"unknown tool '{name}' — available: harness_jobs, harness_job, harness_project, harness_search"}
        except ServiceError as e:
            return {"ok": False, "error": e.message}
        except NotFound:
            return {"ok": False, "error": "not found"}
        except Exception as e:  # observation must never kill the round
            return {"ok": False, "error": f"{e.__class__.__name__}: {str(e)[:200]}"}


# ---------------------------------------------------------------- round logging

def harness_log_round(
    db: Session,
    user,
    job_id: str,
    *,
    model: str,
    round_n: int,
    response_text: str | None,
    tool_calls: list[dict] | None,
    tool_results: list[dict] | None,
    usage: dict | None,
    duration_ms: int,
    turn_text: str | None = None,
) -> int:
    """Record ONE harness round-trip on the chat job (the P4 logging path,
    docs/session-capture.md — the same guarantees: idempotent mirrors, tool
    calls with their argument payloads, one progress line with the EXACT
    usage, job counters accumulating).

    - the assistant's text -> a `message` mirror (entry_hash-deduped, salted
      with the user turn's identity — a resend of the same exchange never
      duplicates, but the same answer on a DIFFERENT turn is a new turn);
    - `usage` accepts either the normalized stream-event shape
      ({"prompt","completion","total"}) or the provider's raw shape
      ({"prompt_tokens",...});
    - each tool call -> a `tool_call` event carrying its id + canonical args
      (deduped by name + args, the gateway rule);
    - each tool result -> an `artifact` event (deduped the same way) — the
      result is part of the record so history reconstruction is faithful;
    - one `progress` event with the exact tokens (ground truth);
    - job.tokens_in/out += the actual numbers."""
    job = jobs_svc._job_for_user(db, job_id, user)
    if job.status in ("completed", "failed"):
        return 0  # raced close — keep the record, drop the append

    rows = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id)))
    seen = {
        d["harness_turn"]
        for e_ in rows
        if isinstance((d := (e_.data or {})).get("harness_turn"), str)
    }

    def _dedup(kind: str, role: str, text: str) -> str:
        # entry_hash(event_type, role, text) — the P3 identity of one logical entry
        h = entry_hash(kind, role, text)
        if h in seen:
            return ""
        seen.add(h)
        return h

    planned: list[tuple[str, str, dict]] = []
    turn_salt = entry_hash("message", "user", turn_text) if (turn_text or "").strip() else ""
    resp_text = (response_text or "").strip()
    if resp_text:
        h = entry_hash("message", "assistant", resp_text, salt=turn_salt)
        if h not in seen:
            seen.add(h)
            planned.append(("message", resp_text, {"harness_turn": h, "role": "assistant"}))
    for tc in tool_calls or []:
        name = str((tc or {}).get("name") or "").strip()
        if not name:
            continue
        call_id = str((tc or {}).get("id") or "") or f"hcall-{round_n}-{len(planned)}"
        canon = gtw.canonical_args(tc.get("arguments"))
        h = _dedup("tool_call", name, canon or "")
        if not h:
            continue
        data: dict = {"harness_turn": h, "harness_call_id": call_id, "harness_tool": name, "harness_round": round_n}
        args_out, truncated = gtw.truncate_args(canon) if canon else ("", False)
        if args_out:
            data["arguments"] = args_out
        if truncated:
            data["truncated"] = True
        planned.append(("tool_call", f"Tool call · {name}", data))
    for tr in tool_results or []:
        name = str((tr or {}).get("name") or "")
        call_id = str((tr or {}).get("id") or "")
        if not name:
            continue
        # the dedupe salt = the CALL's canonical args (a legit repeat of the same
        # tool+args is distinguished the gateway way; resends of the same one aren't)
        args_for_salt = ""
        for tc in tool_calls or []:
            if str((tc or {}).get("id") or "") == call_id and str((tc or {}).get("name") or "") == name:
                args_for_salt = gtw.canonical_args(tc.get("arguments"))
                break
        h = _dedup("tool_result", name, args_for_salt or "")
        if not h:
            continue
        result = tr.get("result")
        if result is not None and not isinstance(result, str):
            try:
                result = json.dumps(result, default=str)
            except Exception:
                result = str(result)
        result = (result or "")
        truncated = len(result) > TOOL_RESULT_LIMIT
        data = {
            "harness_turn": h, "harness_call_id": call_id, "harness_tool": name,
            "harness_round": round_n, "result": result[:TOOL_RESULT_LIMIT], "truncated": truncated,
        }
        planned.append(("artifact", f"Tool result · {name}", data))

    u = None
    if isinstance(usage, dict):
        if "prompt" in usage or "completion" in usage:
            # the normalized stream-event shape ({"prompt","completion","total"})
            p = int(usage.get("prompt") or 0)
            c = int(usage.get("completion") or 0)
            if p or c:
                u = {"prompt": p, "completion": c, "total": int(usage.get("total") or 0) or p + c}
                if usage.get("cost_usd") is not None:
                    u["cost_usd"] = float(usage["cost_usd"])
        else:
            u = gtw.usage_counts(usage)
    if u is not None:
        job.tokens_in = int(job.tokens_in or 0) + u["prompt"]
        job.tokens_out = int(job.tokens_out or 0) + u["completion"]
        if "cost_usd" in u:
            job.cost_usd = float(job.cost_usd or 0) + u["cost_usd"]

    line = [f"harness round {round_n} · {model or 'unknown model'}"]
    data = {"harness_round": round_n, "model": (model or "")[:128], "duration_ms": int(duration_ms or 0)}
    if u is not None:
        line.append(f"{u['prompt']} in / {u['completion']} out tokens")
        data["prompt_tokens"] = u["prompt"]
        data["completion_tokens"] = u["completion"]
        data["total_tokens"] = u["total"]
        if "cost_usd" in u:
            data["cost_usd"] = u["cost_usd"]
    else:
        line.append("usage not reported by provider")
    line.append(f"{int(duration_ms or 0)} ms")
    planned.append(("progress", " · ".join(line), data))

    for type_, text_, d in planned:
        jobs_svc._append_event(db, job, type_, text_, d)
    return len(planned)


def _log_round_thread(user_id: str, chat_id: str, model: str, round_n: int, text: str, tcs: list, results: list, usage: dict, dur_ms: int, turn_text: str | None = None) -> None:
    """harness_log_round in a worker thread (its own session; the stream stays
    free while the DB work runs)."""
    with SessionLocal() as db:
        user_row = db.get(m.User, user_id)
        harness_log_round(
            db, user_row, chat_id,
            model=model, round_n=round_n, response_text=text,
            tool_calls=tcs, tool_results=results, usage=usage, duration_ms=dur_ms,
            turn_text=turn_text,
        )
        db.commit()


# ---------------------------------------------------------------- offline degrade

def evidence_answer(db: Session, user, question: str, chain_error: str = "") -> str:
    """No model reachable at all (local server down, no cloud key, or every
    chain entry REJECTED the call — e.g. an OpenAI 429 quota error): the honest
    degrade — ranked evidence from the work log, the query_ask pattern
    (core/search.ask). The chat stays useful AND says exactly what is missing;
    `chain_error` (the provider's own words, truncated by the caller) replaces
    the generic 'no key configured' guesswork when there IS an answer to relay."""
    question = (question or "").strip()
    found: list[dict] = []
    try:
        found = search_svc.search(db, user, SearchParams(query=question[:500], limit=8))
    except Exception:
        found = []
    cause = (chain_error or "").strip()[:300]
    if not found:
        why = (
            f"the provider answered: {cause}"
            if cause
            else "local LM Studio server down, and no cloud key configured"
        )
        return (
            f"No model is reachable right now ({why}), "
            "and nothing in your work log matches this question yet.\n\n"
            "To get a synthesized answer: start the LM Studio server (or fix/add the provider key under Admin → Models & digests → Provider API keys), then ask again."
        )
    lines = "\n".join(f"- ({r.get('agent')}) {r.get('event', {}).get('text')}" for r in found[:5])
    tail = (
        f"\n\n(The provider answered: {cause} — fix the key, or start LM Studio's local server, for a synthesized answer with citations.)"
        if cause
        else "\n\n(Connect a model — e.g. start LM Studio's local server — for a synthesized answer with citations.)"
    )
    return "No model is reachable — best matches from your work log:\n\n" + lines + tail


# ---------------------------------------------------------------- the loop

def _chunk(text: str, n: int) -> list[str]:
    text = text or ""
    return [text[i:i + n] for i in range(0, len(text), n)] or [""]


async def stream_chat(user, *, chat_key: str | None, message: str, model: str = "auto", project: str | None = None) -> AsyncIterator[dict]:
    """One user turn (programmatic entry — the smoke script): resolve the chat,
    mirror the turn, then run the loop. The HTTP route resolves FIRST (loud
    400/409 BEFORE the stream starts) and then drives _stream_turn with the
    resolved chat id — same two steps, different failure surface.

    SSE-ready events (the router serializes them; the shape is stable for the UI):

      {"type":"chat","id","key","title"}     — first: the resolved chat identity
      {"type":"model","entry"}                — which provision (or "none" offline)
      {"type":"delta","text"}                 — streamed tokens (live, every round)
      {"type":"tool","id","name","arguments"} — a tool call started
      {"type":"tool_done","id","name","ok"}  — a tool result (preview for the chip)
      {"type":"usage","prompt","completion","total"}
      {"type":"warn","message"}               — soft notes (tool budget, degrade)
      {"type":"done","finish"}                — always last

    The loop (plan §5 Phase 2): reconstruct history from the job's log ->
    stream the round (deltas live) -> if the model called tools: execute
    (read-only), log the round with exact usage, feed the results back into
    the log, repeat (<= MAX_TOOL_ROUNDS, deduped by name + canonical args) ->
    otherwise done. No reachable model at all -> the evidence-only degrade
    (the query_ask pattern).
    """
    message = (message or "").strip()
    if not message:
        raise ServiceError(400, "message required")
    if len(message) > MESSAGE_MAX:
        raise ServiceError(400, f"message too long (max {MESSAGE_MAX} chars)")
    with SessionLocal() as db:
        job, key = harness_resolve_chat(db, user, chat_key, message, model_hint=model, project_hint=project)
        harness_mirror_user(db, user, job, message)
        chat_id = job.id
        db.commit()
    yield {"type": "chat", "id": chat_id, "key": key, "title": message[:80]}
    async for ev in _stream_turn(user, chat_id=chat_id, message=message, model=model, project_hint=project):
        yield ev


async def _stream_turn(user, *, chat_id: str, message: str, model: str = "auto", project_hint: str | None = None) -> AsyncIterator[dict]:
    """The loop for ONE turn on an existing (resolved + mirrored) chat."""
    # resolve the model chain (the Phase 1 registry; the per-chat pick wins)
    with SessionLocal() as db:
        pref = (model or "auto").strip()
        if pref in ("", "auto"):
            try:
                pref = (user_value(db, "chat_pref", user.id) or "").strip()
            except Exception:
                pref = ""
        raw_models = admin_value(db, "chat_models")
        models = llm.entries_from_dict(raw_models)
        try:
            entries = llm.resolve_chain(pref, models, llm.parse_chain_ids(settings.harness_chain))
        except llm.LLMError as e:
            raise ServiceError(400, str(e)) from None

    # the attached project (if any) anchors the turn — the model is told to use
    # harness_project for it, so free-form follow-ups stay on the project too
    system_content = SYSTEM_PROMPT
    _proj = (project_hint or "").strip()
    if _proj:
        system_content += (
            f" The user has attached project '{_proj}' to this chat — for anything "
            f"about it, call harness_project('{_proj}') first."
        )
    system = {"role": "system", "content": system_content}
    entry_used: llm.ChatEntry | None = None
    rounds_done = 0
    chain_error = ""  # the REAL cause when the whole chain fails (e.g. 429 no credits)

    for round_n in range(1, MAX_TOOL_ROUNDS + 1):
        # 3 · reconstruct the history from the job's log (stateless re-send)
        with SessionLocal() as db:
            job = db.get(m.Job, chat_id)
            if job is None:
                raise ServiceError(404, "chat not found")
            msgs = [system] + reconstruct_history(db, job)

        async def _round_stream() -> AsyncIterator[tuple[llm.ChatEntry, dict]]:
            if entry_used is None:
                async for entry, ev in llm.chat_stream_auto(entries, msgs, tools=HARNESS_TOOLS, max_tokens=settings.harness_max_tokens):
                    yield entry, ev
            else:
                async for ev in llm.chat_stream(entry_used, msgs, tools=HARNESS_TOOLS, max_tokens=settings.harness_max_tokens):
                    yield entry_used, ev

        t0 = time.perf_counter()
        text_parts: list[str] = []
        tcs: list[dict] = []
        usage: dict | None = None
        finish = ""
        try:
            async for entry, ev in _round_stream():
                if entry_used is None:
                    entry_used = entry
                    yield {"type": "model", "entry": entry.id}
                t = ev.get("type")
                if t == "delta":
                    text_parts.append(ev.get("text") or "")
                    yield ev
                elif t == "tool_calls":
                    tcs.extend(ev.get("calls") or [])
                elif t == "usage":
                    usage = ev
                elif t == "done":
                    finish = ev.get("finish") or ""
        except llm.LLMError as e:
            if entry_used is None:
                # the whole chain is unreachable — keep the provider's own words
                # (e.g. "openai: HTTP 429 — no credits remaining") for the degrade
                chain_error = str(e)[:300]
                break
            with SessionLocal() as db:
                db_job = db.get(m.Job, chat_id)
                jobs_svc._append_event(db, db_job, "error", f"harness round {round_n} failed · {str(e)}", {"harness_error": True})
                db.commit()
            yield {"type": "warn", "message": f"model failed mid-round: {str(e)[:200]}"}
            yield {"type": "done", "finish": "error"}
            return

        dur_ms = int((time.perf_counter() - t0) * 1000)

        # 4 · tool calls? execute (read-only), yield the chips, collect results
        results: list[dict] = []
        for i, tc in enumerate(tcs):
            name = str((tc or {}).get("name") or "")
            call_id = str((tc or {}).get("id") or "") or f"hcall-{round_n}-{i}"
            args_raw = (tc or {}).get("arguments")
            try:
                args = json.loads(args_raw) if isinstance(args_raw, str) and args_raw.strip() else {}
            except Exception:
                args = {}
            if not isinstance(args, dict):
                args = {}
            yield {"type": "tool", "id": call_id, "name": name, "arguments": args}
            try:
                result = await asyncio.to_thread(_exec_tool_sync, user, name, args)
            except Exception as e:
                result = {"ok": False, "error": f"{e.__class__.__name__}: {str(e)[:200]}"}
            results.append({"id": call_id, "name": name, "result": result})
            yield {
                "type": "tool_done", "id": call_id, "name": name, "ok": bool(result.get("ok")),
                "preview": _tool_preview(name, result),
            }

        # 5 · log the round (mirrors + tool events + EXACT usage + counters)
        try:
            await asyncio.to_thread(
                _log_round_thread, user.id, chat_id,
                entry_used.model if entry_used else "none",
                round_n, "".join(text_parts), tcs, results, usage, dur_ms, message,
            )
        except Exception:
            pass  # observation never breaks the stream (the P4 rule)

        rounds_done = round_n
        if not tcs:
            yield {"type": "usage", **(usage or {"prompt": 0, "completion": 0, "total": 0})}
            yield {"type": "done", "finish": finish or "stop"}
            return
        # tool results are now in the log — the next iteration reconstructs them

    # 6a · the round cap was hit with pending tool work — stop honestly
    if rounds_done >= MAX_TOOL_ROUNDS:
        yield {"type": "warn", "message": f"tool budget reached ({MAX_TOOL_ROUNDS} rounds) — stopping with what the model has said"}
        yield {"type": "done", "finish": "tool_budget"}
        return

    # 6b · the offline degrade — no entry in the chain answered at all
    if chain_error:
        yield {"type": "warn", "message": f"no model answered the chain: {chain_error}"}
    with SessionLocal() as db:
        answer = evidence_answer(db, user, message, chain_error)
        db_job = db.get(m.Job, chat_id)
        degrade_data = {"harness_round": 0, "model": "none", "offline": True}
        if chain_error:
            degrade_data["error"] = chain_error
        jobs_svc._append_event(
            db, db_job, "progress",
            "no model reachable — evidence-only answer (query_ask pattern)",
            degrade_data,
        )
        # The degrade IS the assistant's turn — mirror it onto the record (the
        # entry_hash idiom harness_log_round uses) so it survives the UI's
        # post-done record swap and every reload: the honest answer (with the
        # provider's own error) stays in the thread, not just the live view.
        rows = db.scalars(select(m.Event).where(m.Event.job_id == db_job.id))
        seen = {
            d["harness_turn"]
            for e_ in rows
            if isinstance((d := (e_.data or {})).get("harness_turn"), str)
        }
        turn_salt = entry_hash("message", "user", message) if (message or "").strip() else ""
        h = entry_hash("message", "assistant", answer, salt=turn_salt)
        if h not in seen:
            jobs_svc._append_event(db, db_job, "message", answer, {"harness_turn": h, "role": "assistant"})
        db.commit()
    yield {"type": "model", "entry": "none"}
    for chunk in _chunk(answer, 48):
        yield {"type": "delta", "text": chunk}
    yield {"type": "usage", "prompt": 0, "completion": 0, "total": 0}
    yield {"type": "done", "finish": "offline"}


# ---------------------------------------------------------------- chat state (archive / trash)

def _chat_job(db: Session, user, job_id: str) -> m.Job:
    job = db.get(m.Job, job_id)
    if job is None or job.user_id != user.id or job.surface != SURFACE_CHAT:
        raise NotFound("chat")
    return job


def _trashed_at(job: m.Job) -> str | None:
    v = (job.meta or {}).get("harness_trashed_at")
    return v if isinstance(v, str) and v else None


def _chat_view(job: m.Job) -> dict:
    trashed_at = _trashed_at(job)
    delete_in_days = None
    if trashed_at:
        try:
            t = datetime.fromisoformat(trashed_at)
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            age = (_now() - t).total_seconds()
            delete_in_days = max(0, math.ceil((TRASH_TTL_SECONDS - age) / 86_400))
        except ValueError:
            pass
    return {
        "id": job.id,
        "key": (job.meta or {}).get("harness_chat") or "",
        "title": (job.task or "")[:80],
        "status": job.status,
        "archived": bool((job.meta or {}).get("harness_archived")),
        "trashed": trashed_at is not None,
        "trashed_at": trashed_at,
        "delete_in_days": delete_in_days,
        "model": (job.meta or {}).get("harness_model") or "",
        "project": (job.meta or {}).get("harness_project") or "",
        "tokens_in": int(job.tokens_in or 0),
        "tokens_out": int(job.tokens_out or 0),
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def list_chats(db: Session, user) -> dict:
    """GET /api/v1/harness/chats — the rail in one read (the locked mockup's
    three groups: active · collapsible archived · collapsible trash below it).
    `delete_in_days` is the trash countdown (30-day auto-delete)."""
    jobs = list(db.scalars(select(m.Job).where(m.Job.user_id == user.id, m.Job.surface == SURFACE_CHAT).order_by(m.Job.updated_at.desc())))
    chats = []
    for j in jobs:
        v = _chat_view(j)
        v["turns"] = len(list(db.scalars(select(m.Event).where(m.Event.job_id == j.id, m.Event.type == "message"))))
        chats.append(v)
    return {"chats": chats}


def get_chat(db: Session, user, job_id: str) -> dict:
    """GET /api/v1/harness/chats/{id} — the thread: turns + tool chips +
    per-round usage (everything reconstructed from the job's event log)."""
    job = _chat_job(db, user, job_id)
    v = _chat_view(job)
    events = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq, m.Event.id)))
    turns = [
        {"seq": e.seq, "role": (e.data or {}).get("role"), "text": e.text, "at": e.created_at}
        for e in events if e.type == "message"
    ]
    tools = []
    for e in events:
        d = e.data or {}
        if e.type == "tool_call" and isinstance(d.get("harness_call_id"), str):
            tools.append({
                "seq": e.seq, "id": d["harness_call_id"], "name": d.get("tool"),
                "arguments": d.get("arguments") or "", "at": e.created_at,
            })
        elif e.type == "artifact" and isinstance(d.get("harness_call_id"), str):
            for t in tools:
                if t["id"] == d["harness_call_id"]:
                    raw = d.get("result") or ""
                    try:  # same friendly one-liner as the live chip (mockup contract)
                        t["result_preview"] = _tool_preview(d.get("harness_tool") or t["name"], json.loads(raw))
                    except Exception:
                        t["result_preview"] = raw[:140]
                    break
    usage = [
        {"seq": e.seq, "round": (e.data or {}).get("harness_round"), "model": (e.data or {}).get("model"),
         "prompt": (e.data or {}).get("prompt_tokens"), "completion": (e.data or {}).get("completion_tokens"),
         "total": (e.data or {}).get("total_tokens"), "at": e.created_at}
        for e in events if e.type == "progress" and isinstance((e.data or {}).get("harness_round"), int)
    ]
    v.update({"turns": turns, "tools": tools, "usage": usage})
    return v


def set_chat_state(db: Session, user, job_id: str, action: str) -> dict:
    """PATCH /api/v1/harness/chats/{id} — the locked mockup's rail actions:
    archive (filed in the collapsed group, still chatable) · trash (30-day
    auto-delete, refuses new turns) · restore (back to the active list)."""
    job = _chat_job(db, user, job_id)
    meta = dict(job.meta or {})
    if action == "archive":
        meta["harness_archived"] = True
        meta.pop("harness_trashed_at", None)
    elif action == "restore":
        meta.pop("harness_archived", None)
        meta.pop("harness_trashed_at", None)
    elif action == "trash":
        meta.pop("harness_archived", None)
        meta["harness_trashed_at"] = _now().isoformat()
    else:
        raise ServiceError(400, "action must be one of: archive | restore | trash")
    job.meta = meta
    return _chat_view(job)


def reap_trashed_chats(db: Session, max_age_seconds: int = TRASH_TTL_SECONDS) -> int:
    """The worker's trash reaper (the stalled-request idiom): PURGE chats
    trashed more than `max_age_seconds` ago (locked mockup: 30 days). The job
    row goes; its events cascade. Returns the number purged."""
    now = _now()
    purged = 0
    jobs = list(db.scalars(select(m.Job).where(m.Job.surface == SURFACE_CHAT)).all())
    for j in jobs:
        ts = _trashed_at(j)
        if not ts:
            continue
        try:
            t = datetime.fromisoformat(ts)
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        if (now - t).total_seconds() >= max_age_seconds:
            db.delete(j)
            purged += 1
    return purged
