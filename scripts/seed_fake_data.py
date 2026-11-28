"""Seed CLEARLY-FAKE test data into the `demo` workspace (real + fake combination board).

Design
- The `demo` user already holds real build data (the scout/finisher retry-client
  story). The 10 fake jobs join the same board, so one login shows the
  combination; every fake row is unmistakable:
  * task names start with `[FAKE]`
  * agents are named `fake-*` and tagged `fake`
  * jobs carry `meta = {"fake": true}`
- Deterministic + offline: no LLM calls. Digests fall back to the template,
  embeddings use the local hash embedder (pre-seeded directly, so no network wait).
- Idempotency guard: refuses to run if [FAKE] jobs already exist.
- Timestamps are spread over the previous ~130h so the board shows a real mix of
  "just now / hours / days" — the real jobs stay at their original times.

Usage:  python scripts/seed_fake_data.py [--fresh]   (gateway running, default :8100)
  --fresh  delete the previously seeded [FAKE] data first, then reseed
"""

import os
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root

import httpx

API = os.environ.get("DOKKAEBI_API", "http://127.0.0.1:8100").rstrip("/")
USERNAME = "demo"  # real build data lives here; fake rows join this board


def call(method: str, path: str, token: str = "", body: dict | None = None) -> dict:
    r = httpx.request(
        method, API + path, json=body,
        headers={"X-Dokkaebi-Token": token, "content-type": "application/json"}, timeout=30,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r.json() if r.text else {}


# ------------------------------------------------------------------ fake content

AGENTS = [
    ("fake-forge", "anthropic", "claude-sonnet-4"),
    ("fake-quill", "openai", "gpt-4o"),
    ("fake-bolt", "ollama", "llama3.2:3b"),
]

CTX_CRON = """# Context — [FAKE] Migrate cron jobs to the durable worker queue

## Goal
Every scheduled task goes through worker_queue (claim/mark) so it survives restarts.

## Done
- Inventoried 6 cron entries; 4 map 1:1 to queue kinds.
- Scheduler adapter interface agreed (trigger stays in cron, work goes to the queue).

## Next steps
- Implement retry-backoff column + claim/mark for the scheduler adapter.
- Remove the last 2 inline cron handlers.

## Constraints
- No new services. Queue stays a table (v1).
"""

CTX_REDACT = """# Context — [FAKE] Redaction pass: scrub secrets from event payloads

## Goal
Event payloads may contain pasted secrets; detect at ingest, redact at read (audit-safe).

## Done
- Pattern inventory: dkb_*, Bearer, AKIA*, sk-*, JWTs, private-key headers.
- Two-stage design agreed (flag at ingest, redact in read path, keep audit trail).

## Next steps
- Implement the read-path redactor + unit tests over the pattern catalog.

## Constraints
- Never mutate stored rows; redaction is a view.
"""

DIFF_LIMITER = """--- a/server/middleware.py
+++ b/server/middleware.py
@@
+class Bucket:
+    def __init__(self, rate, burst):
+        self.rate, self.burst, self.tokens = rate, burst, burst
+
+def limit(user_id, route, req):
+    b = registry.setdefault(user_id, {}).setdefault(route, Bucket(*ROUTES[route]))
+    if not b.try_take(req):
+        raise HTTPException(429, headers={"Retry-After": "1"})
"""

DIFF_CSV = """--- a/core/export.py
+++ b/core/export.py
@@
+def csv_rows(events):
+    yield "user,agent,job,seq,type,text,at"
+    for e in events:
+        yield ",".join(_cell(x) for x in (e.user, e.agent, e.job_id, e.seq, e.type, e.text, e.at))
+
+def _cell(v):
+    v = str(v)
+    return '"' + v.replace('"', '""') + '"' if any(c in v for c in ',"\\n') else v
"""

DIFF_BATCH = """--- a/core/ingest.py
+++ b/core/ingest.py
@@
+class BatchWriter:
+    def __init__(self, n=50, flush_ms=200):
+        self.n, self.flush_ms, self.buf = n, flush_ms, []
+    def add(self, ev):
+        self.buf.append(ev)
+        if len(self.buf) >= self.n or self.due():
+            self.flush()
"""

DIFF_WS = """--- a/web/lib/api.ts
+++ b/web/lib/api.ts
@@
+let backoff = 250;
 function onclose() {
-  setTimeout(connect, 0);
+  setTimeout(connect, backoff);
+  backoff = Math.min(backoff * 2, 8000);
+}
+function onopen() { backoff = 250; }
"""

DIFF_OLLAMA = """--- a/core/llm.py
+++ b/core/llm.py
@@
-def _ollama_list():
-    return []
+def _ollama_list():
+    r = httpx.get(f"{base()}/api/tags", timeout=30)
+    return [m["name"] for m in r.json().get("models", [])]
"""

DIFF_CONTRAST = """--- a/web/components/ui.tsx
+++ b/web/components/ui.tsx
@@
-  muted: "text-zinc-500",
+  muted: "text-zinc-400",
-  badge: "border-zinc-800 text-zinc-500",
+  badge: "border-zinc-700 text-zinc-300",
"""

# job specs: (task, agent_idx, ops)  — ops run in order against the REST API
JOBS: list[tuple[str, int, list[tuple]]] = [
    (
        "[FAKE] Refactor auth middleware to per-session tokens", 0,
        [
            ("log", "progress", "Audited current token handling across the gateway routes."),
            ("log", "decision", "Keep bearer header; add server-side session token + rotation on re-login."),
            ("log", "tool_call", "grep -rn 'X-Dokkaebi-Token' server/ (12 hits) — mapping all call sites."),
            ("log", "progress", "Drafting session table schema and the rotation helper."),
            ("status", {"progress": 40, "tokens_in": 18422, "tokens_out": 6210}),
        ],
    ),
    (
        "[FAKE] Migrate cron jobs to the durable worker queue", 1,
        [
            ("log", "progress", "Inventoried 6 cron entries; 4 map 1:1 to queue kinds."),
            ("log", "decision", "Cron stays only as the trigger; all work goes through worker_queue."),
            ("handoff", CTX_CRON, DIFF_BATCH, "Context window ~80% — checkpointing before the scheduler adapter."),
            ("log", "progress", "Resumed from snapshot v1 (fake-forge picked up); implementing claim/mark for the scheduler."),
            ("log", "decision", "Adding retry-backoff column to worker_queue for failed scheduler runs."),
            ("handoff", CTX_CRON, DIFF_BATCH, "Stopping for the night; next agent finishes the scheduler adapter + removes the last 2 inline handlers."),
        ],
    ),
    (
        "[FAKE] Add rate limiting to the REST gateway", 0,
        [
            ("log", "progress", "Token-bucket middleware keyed by user token, per route."),
            ("code", "Rate limiter v1", DIFF_LIMITER, "", ""),
            ("review", "request_changes", "Burst size is hardcoded — make it configurable per route, and set Retry-After on 429."),
            ("log", "progress", "Parameterized burst per route; 429 now carries Retry-After."),
            ("code", "Rate limiter v2 (per-route burst)", DIFF_LIMITER, "", "a1b2c3d"),
            ("review", "approve", "Clean. Per-route buckets + Retry-After. Ship it."),
            ("status", {"progress": 100, "tokens_in": 25104, "tokens_out": 9310, "cost_usd": 0.11}),
            ("complete", "Rate limiting shipped: per-route buckets, configurable, documented with the 429 contract.", ""),
        ],
    ),
    (
        "[FAKE] Fix flaky WebSocket reconnect in the dashboard client", 2,
        [
            ("log", "progress", "Reproduced: WS drops after 60s idle, then a reconnect storm follows."),
            ("log", "error", "Reconnect storm confirmed: 14 sockets opened in 5s — missing backoff in the WS client."),
            ("log", "tool_call", "Drafted backoff patch (see proposed diff) — not committed."),
            ("code", "WS reconnect backoff (proposed)", DIFF_WS, "", ""),
            ("log", "error", "Hit model context limit mid-fix before writing a handoff. Resume from this event log: finish the backoff, cap 8s, reset on open."),
            ("fail", "Agent lost context before a handoff was written. The proposed diff is attached to this job — resume from it."),
        ],
    ),
    (
        "[FAKE] Add CSV export endpoint for the work log", 1,
        [
            ("log", "progress", "Spec'd CSV columns: user, agent, job, seq, type, text, at."),
            ("log", "tool_call", "Wrote streaming serializer (10k rows in one pass) + property tests over quoting."),
            ("code", "CSV export serializer", DIFF_CSV, "", ""),
            ("log", "progress", "Serializer diff is up for review — endpoint wiring waits on it."),
            ("status", {"progress": 70, "tokens_in": 12750, "tokens_out": 5402}),
        ],
    ),
    (
        "[FAKE] Batch event ingestion for high-volume agents", 0,
        [
            ("log", "progress", "Measured write path: 1 commit per event, ~2ms each on SQLite."),
            ("log", "decision", "Batch N=50 or 200ms flush (whichever first); keep per-event seq assignment."),
            ("code", "Batch writer (draft)", DIFF_BATCH, "", ""),
            ("log", "note", "Paused at user request — migration drafted, NOT applied. Resume from the diff."),
            ("status", {"progress": 55}),
            ("pause",),
        ],
    ),
    (
        "[FAKE] Harden the Ollama bridge (timeouts + model discovery)", 2,
        [
            ("log", "progress", "Model discovery: /api/tags now feeds the agent picker."),
            ("log", "decision", "30s per-request timeout; fall back to local-hash embeddings when the model is absent."),
            ("code", "Ollama model discovery", DIFF_OLLAMA, "", ""),
            ("review", "approve", "Good fallback behavior. Approved."),
            ("status", {"progress": 100, "tokens_in": 9810, "tokens_out": 4102, "cost_usd": 0.02}),
            ("complete", "Bridge hardened: timeouts, model discovery, offline fallback.", ""),
        ],
    ),
    (
        "[FAKE] Semantic index rebuild endpoint", 1,
        [
            ("log", "progress", "Plan: POST /api/v1/embeddings/rebuild — re-embed un-embedded events in chunks of 50."),
            ("log", "decision", "Idempotent: rows with an existing vector are skipped unless force=true."),
            ("log", "progress", "Chunking done; progress reported per chunk (worker_queue kind=embed)."),
            ("log", "tool_call", "Benchmark: 5k events, local-hash — 4.1s single-process, no lock contention on the board."),
            ("log", "decision", "Rebuild never blocks the write path; it is always an async drain of the same queue."),
            ("log", "progress", "Backfill path tested against a 10k-event fixture: 0 failures, vectors stable (deterministic embedder)."),
            ("log", "error", "Edge case: event text >2000 chars — truncation confirmed at embed time, not at store time (good)."),
            ("log", "progress", "Added metrics: embedded_total, skipped, failed — exposed in the job's status counters."),
            ("log", "decision", "Docs: the endpoint is for operators; agents never call it directly."),
            ("log", "tool_call", "Property test: rebuild twice in a row → identical vectors, second run is a no-op."),
            ("log", "progress", "Wrapping up: final review of the chunk loop + error surfacing in worker logs."),
            ("status", {"progress": 65, "tokens_in": 41230, "tokens_out": 15877}),
        ],
    ),
    (
        "[FAKE] Redaction pass: scrub secrets from event payloads", 0,
        [
            ("log", "progress", "Pattern inventory: dkb_*, Bearer, AKIA*, sk-*, JWTs, private-key headers."),
            ("handoff", CTX_REDACT, "", "First checkpoint — pattern catalog drafted."),
            ("log", "decision", "Two-stage: flag at ingest, redact in the read path (stored rows stay untouched — audit-safe)."),
            ("handoff", CTX_REDACT, "", "Design frozen; handing off the implementation."),
            ("log", "progress", "Regex catalog v2: added JWT + private-key headers; 23 test vectors green."),
            ("handoff", CTX_REDACT, "", "Handing off: next agent implements the read-path redactor + tests."),
        ],
    ),
    (
        "[FAKE] Dashboard dark-mode contrast audit", 2,
        [
            ("log", "progress", "Audited 14 components against WCAG AA (4.5:1); 3 failed."),
            ("code", "Contrast fixes (badges, muted text, empty states)", DIFF_CONTRAST, "", ""),
            ("review", "approve", "All three pass now. Merged."),
            ("status", {"progress": 100, "tokens_in": 6420, "tokens_out": 2210, "cost_usd": 0.01}),
            ("complete", "Fixed contrast on status badges, muted text, and empty states.", ""),
        ],
    ),
]


# ------------------------------------------------------------------ run

def _delete_fake() -> None:
    """Remove previously seeded fake data (dependency order; safe without FK pragma)."""
    import sqlite3

    from core.db import engine

    with engine.begin() as c:
        jobs = [r[0] for r in c.exec_driver_sql("select id from jobs where task like '[FAKE]%'").fetchall()]
        if not jobs:
            return
        marks = ",".join("?" * len(jobs))
        for table, col in [
            ("review_comments", "code_change_id in (select id from code_changes where job_id in (" + marks + "))"),
            ("code_changes", f"job_id in ({marks})"),
            ("context_snapshots", f"job_id in ({marks})"),
            ("summaries", f"job_id in ({marks})"),
            ("events", f"job_id in ({marks})"),
            ("jobs", f"id in ({marks})"),
        ]:
            c.exec_driver_sql(f"delete from {table} where {col}", tuple(jobs))
        c.exec_driver_sql("delete from agents where name like 'fake-%'")
        print(f"  --fresh: removed {len(jobs)} fake jobs + fake agents")


def main() -> None:
    fresh = "--fresh" in sys.argv[1:]
    token = call("POST", "/api/v1/users", body={"username": USERNAME})["token"]

    existing = call("GET", "/api/v1/jobs?limit=100", token)["jobs"]
    has_fake = any(j["task"].startswith("[FAKE]") for j in existing)
    if has_fake and not fresh:
        print("ABORT: [FAKE] jobs already exist — re-run with --fresh to replace them.")
        sys.exit(0)
    if has_fake and fresh:
        _delete_fake()

    agents = [
        call("POST", "/api/v1/agents", token,
             {"name": n, "provider": p, "model": m, "tags": ["fake", "demo"]})
        for n, p, m in AGENTS
    ]

    seeded_jobs = []
    for i, (task, ai, ops) in enumerate(JOBS):
        job = call("POST", "/api/v1/jobs", token,
                   {"agent_id": agents[ai]["id"], "task": task,
                    "repo": "dokkaebi (fake)", "branch": "main", "meta": {"fake": True}})
        seeded_jobs.append((i, task, job["id"]))
        for op in ops:
            kind = op[0]
            if kind == "log":
                call("POST", f"/api/v1/jobs/{job['id']}/events", token,
                     {"job_id": job["id"], "type": op[1], "text": op[2]})
            elif kind == "status":
                call("PATCH", f"/api/v1/jobs/{job['id']}/status", token, op[1])
            elif kind == "pause":
                call("PATCH", f"/api/v1/jobs/{job['id']}/status", token, {"status": "paused"})
            elif kind == "code":
                call("POST", f"/api/v1/jobs/{job['id']}/code", token,
                     {"title": op[1], "diff": op[2], "base_sha": op[3], "head_sha": op[4]})
            elif kind == "review":
                change = call("GET", f"/api/v1/jobs/{job['id']}/code", token)["code_change"]
                call("PATCH", f"/api/v1/code/{change['id']}", token,
                     {"action": op[1], "comment": op[2]})
            elif kind == "handoff":
                call("POST", f"/api/v1/jobs/{job['id']}/handoff", token,
                     {"context_md": op[1], "diff": op[2], "summary_note": op[3]})
            elif kind == "complete":
                call("POST", f"/api/v1/jobs/{job['id']}/complete", token,
                     {"summary_note": op[1], "diff": op[2]})
            elif kind == "fail":
                call("POST", f"/api/v1/jobs/{job['id']}/fail", token, {"reason": op[1]})
        print(f"  seeded: {task}")

    # ---- timestamps: spread fake jobs over the previous ~130h (real jobs untouched)
    import core.models  # noqa: F401  (register metadata)
    from core.db import SessionLocal
    from core import models as m
    from core.embeddings import _hash_embed
    from sqlalchemy import select

    rng = random.Random(42)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with SessionLocal() as db:
        for i, task, job_id in seeded_jobs:
            base = now - timedelta(hours=18 + i * 12, minutes=rng.randint(0, 50))
            events = list(db.scalars(select(m.Event).where(m.Event.job_id == job_id).order_by(m.Event.seq)))
            span_min = 8 * max(len(events), 2)
            for n, e in enumerate(events):
                e.created_at = base + timedelta(minutes=n * (span_min // max(len(events), 1)))
            # original created_at still reflects true creation order — keep it so v2 > v1
            changes = list(db.scalars(select(m.CodeChange).where(m.CodeChange.job_id == job_id).order_by(m.CodeChange.created_at)))
            for ci, cc in enumerate(changes):  # stagger: v2 must read as newer than v1
                cc.created_at = base + timedelta(minutes=int(span_min * 0.6) + 15 * ci)
                for rc in db.scalars(select(m.ReviewComment).where(m.ReviewComment.code_change_id == cc.id)):
                    rc.created_at = cc.created_at + timedelta(minutes=9)
            for v, sn in enumerate(db.scalars(select(m.ContextSnapshot).where(m.ContextSnapshot.job_id == job_id).order_by(m.ContextSnapshot.version))):
                sn.created_at = base + timedelta(minutes=int(span_min * (0.7 + 0.08 * v)))
            for su in db.scalars(select(m.Summary).where(m.Summary.job_id == job_id)):
                su.created_at = base + timedelta(minutes=int(span_min * 0.95))
            job = db.get(m.Job, job_id)
            job.created_at = base
            job.updated_at = events[-1].created_at if events else base
            if job.status in ("completed", "failed"):
                job.finished_at = (events[-1].created_at if events else base) + timedelta(minutes=4)
            # deterministic local embedding (no network, instant)
            for e in events:
                if e.embedding is None:
                    e.embedding, e.embedded_by = _hash_embed(e.text or ""), "local-hash"
        db.commit()
        print("  timestamps spread + events embedded (local-hash)")

    # ---- drain the worker queue (digests template-fallback; embeds already done)
    from worker import main as w

    while w.process_one():
        pass
    print("  worker queue drained")

    board = call("GET", "/api/v1/jobs?limit=100", token)["jobs"]
    print(f"\nBOARD for user '{USERNAME}': {len(board)} jobs")
    print("\nNOTE: the demo token was reissued — old browser sessions are logged out.")
    print(f"new token: {token}")
    for j in sorted(board, key=lambda x: x["updated_at"], reverse=True):
        print(f"  {j['status']:<10} {j['progress']:>3}%  {j['agent']['name']:<11} {j['task'][:58]}")
    print(f"\nLogin with username '{USERNAME}' (or any reissued dkb_ token) to see this board.")


if __name__ == "__main__":
    main()
