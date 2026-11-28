"""Seed the REAL build work (this project's actual development history) into the
`demo` workspace, as example data.

Honesty rules — this is different from scripts/seed_fake_data.py:
- Every event is a true statement of work that actually happened (build phase +
  the semantic-search/query.ask increment + this session's fixes).
- Attribution is the real builder: Qwen 3.8 via LM Studio (agent `builder`).
- Artifacts carry the actual code that was written (short excerpts).
- No invented reviews, no invented failures.
- Tasks are prefixed `Build:` and carry meta.real=true — clearly the genuine
  work, distinct from both the canned demo story and the [FAKE] dataset.

Usage:  python scripts/seed_build_work.py [--fresh]
"""

import os
import sys
from datetime import datetime, timedelta

if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root

import httpx

API = os.environ.get("DOKKAEBI_API", "http://127.0.0.1:8100").rstrip("/")
USERNAME = "demo"


def call(method: str, path: str, token: str = "", body: dict | None = None) -> dict:
    r = httpx.request(
        method, API + path, json=body,
        headers={"X-Dokkaebi-Token": token, "content-type": "application/json"}, timeout=30,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r.json() if r.text else {}


# ------------------------------------------------------------------ real history

DIFF_EMBED = """--- a/worker/main.py
+++ b/worker/main.py
@@
+def _embed(payload: dict) -> str:
+    with SessionLocal() as db:
+        event = db.get(m.Event, int(payload.get("event_id", 0)))
+        if event is None:
+            return "event gone"
+        if event.embedding:
+            return "already embedded"
+        vec, used = embeddings.embed(event.text or "")
+        event.embedding = vec
+        event.embedded_by = used
+        db.commit()
+    return used
+
+def process_one() -> bool:
+    row_id = _claim()
+    if row_id is None:
+        return False
+    ...  # digest | embed dispatch; done/failed marking
+    return True
"""

DIFF_QUERY = """--- a/server/main.py
+++ b/server/main.py
@@
+@app.post("/api/v1/query")
+def ask(payload: s.AskParams, user: AuthUser = Depends(user_dep)) -> dict:
+    with SessionLocal() as db:
+        return service.ask(db, user, payload.question)
"""

DIFF_401 = """--- a/web/lib/api.ts
+++ b/web/lib/api.ts
@@
+  if (r.status === 401 && auth) {
+    if (typeof window !== "undefined") localStorage.removeItem("dokkaebi_token");
+    const e: any = new Error("session expired — please log in again");
+    e.auth = true;
+    throw e;
+  }
"""

# (task, ops, hours_ago_end, span_hours) — ops run in order
JOBS = [
    (
        "Build: core platform (gateway, MCP, worker, tests, dashboard v1)",
        [
            ("log", "decision", "Stack: FastAPI + mcp SDK 2.x (FastMCP renamed) + Next.js; Postgres prod / SQLite dev; queue as a worker_queue table (portable, Redis later)."),
            ("log", "decision", "Per-user isolation: user → agents → jobs → events. The record always answers 'which user's which agent did this'."),
            ("log", "progress", "Core: agent registry, jobs, append-only events, versioned handoffs (context.md + diff), in-house code review (no GitHub), digests with template fallback."),
            ("log", "progress", "Surfaces: MCP stdio + streamable-HTTP, REST + WebSocket live feed, GET /api/v1/tools publishing schemas for function-calling clients."),
            ("log", "tool_call", "pytest 4/4 + scripts/smoke.py OK — full two-agent handoff story over real HTTP (canned demo scenario)."),
            ("log", "progress", "Dashboard v1: at-a-glance board (live WS), job timeline, code review UI, work-log search."),
            ("log", "note", "Scale posture: 10 users in test phase; HA Postgres, event partitioning, pgvector/HNSW, Redis queue staged as later steps."),
            ("complete", "Core platform built and verified. Next on roadmap: semantic search + query.ask NL assistant.", ""),
        ],
        30, 8,
    ),
    (
        "Build: semantic search + query.ask increment",
        [
            ("log", "decision", "Handoff audit: embeddings/models/llm/service applied; worker embed kind, REST/MCP query surfaces, UI + tests still missing."),
            ("log", "progress", "Worker: added the embed kind — openai → ollama → local-hash chain, L2-normalized vector stored as JSON on the event row; refactored claim/dispatch into process_one() so tests can drain the queue in-process."),
            ("artifact", DIFF_EMBED, "worker/main.py — _embed + process_one"),
            ("log", "progress", "Surfaces: POST /api/v1/query + query_ask MCP tool + AskParams schema + tools/contract mappings."),
            ("artifact", DIFF_QUERY, "server/main.py — /api/v1/query route"),
            ("log", "progress", "Dashboard: Ask box (answer + model badge + clickable sources), semantic/text match badges with scores, api.query()."),
            ("log", "tool_call", "pytest -q → 5/5 (new: embed → semantic hit with match+score; ask → offline fallback with cited sources)."),
            ("log", "error", "Live run: 'no such column: embedded_by' — dev DB was pre-migration-0002; alembic upgrade head → 0002 (head)."),
            ("log", "error", "embed() burned ~4.4s per connection-refused on this host with the 45s LLM timeout; added DOKKAEBI_EMBED_TIMEOUT_SECONDS=3 → test suite 65s → 8s."),
            ("log", "progress", "Local-hash embedder hardened: punctuation-aware tokenizer + OLLAMA_HOST support."),
            ("log", "tool_call", "Live: search 'retry jitter backoff' → top hit semantic 0.436; ask → offline fallback, 2 cited sources."),
            ("log", "note", "Docs: README roadmap, ARCHITECTURE scale table, .env.example updated; roadmap item marked complete."),
            ("complete", "Semantic search + query.ask shipped: portable JSON vectors, always-works fallback chain, offline-first.", ""),
        ],
        1.4, 1.4,
    ),
    (
        "Build: example dataset (10 [FAKE] tasks)",
        [
            ("log", "decision", "Separation: [FAKE] prefix + fake-* agents + meta.fake, on the same board as real data; timestamps spread over 5 days; idempotent with --fresh."),
            ("log", "progress", "10 tasks covering every state: active ×3 (40/70/65%), handoff ×2 (v2 and v3 chains), completed ×3, failed ×1 (no handoff), paused ×1; review arcs; a 12-event long timeline."),
            ("log", "tool_call", "seed run: 10/10 jobs; board = 11 jobs (1 real story + 10 fake); queue drained; events embedded locally."),
            ("log", "error", "Bug: code changes v1/v2 got identical created_at → 'latest' resolved by UUID order; fixed by staggering on true creation order."),
            ("log", "tool_call", "Verified: v2/approved is latest change; handoff chain v1→v3 with context.md; search + ask work over the dataset."),
            ("complete", "Example dataset in place. Reseedable: scripts/seed_fake_data.py --fresh", ""),
        ],
        0.9, 0.7,
    ),
    (
        "Build: dashboard 401 recovery after token reissue",
        [
            ("log", "error", "User hit raw '401 {\"detail\":\"invalid token\"}' on the board after seeding reissued the demo token (by design, old tokens die)."),
            ("log", "decision", "req() detects 401 → drops the dead token, raises a distinct auth error; board bounces to the login screen; job page redirects; load() no-ops without a session so it never hammers the API."),
            ("artifact", DIFF_401, "web/lib/api.ts — 401 recovery in req()"),
            ("log", "tool_call", "next build → clean (strict TS); web restarted; healthz ok."),
            ("complete", "Dead tokens now recover to the login screen instead of an error panel.", ""),
        ],
        0.45, 0.35,
    ),
    (
        "Build: correct agent attribution (placeholders → real model)",
        [
            ("log", "decision", "The demo script's claude-sonnet-4 / gpt-4o agent labels were placeholder metadata to exercise the provider-tag UI — Claude and GPT did none of that work. Real builder: Qwen 3.8 via LM Studio."),
            ("log", "progress", "Corrected 4 agent records (scout, finisher, asker ×2) → lmstudio:qwen3-8b; provenance note written into the real jobs' metadata."),
            ("log", "progress", "examples/demo_agents.py: honest defaults (real builder model) + DOKKAEBI_DEMO_A_*/B_* overrides for when other provider tags are wanted; honesty note in the docstring."),
            ("log", "tool_call", "Repo audit: remaining claude/gpt strings are only legitimate platform support — digest chain options, schema examples, the OpenAI function-calling example, tests, [FAKE] data."),
            ("complete", "Board now shows lmstudio:qwen3-8b on the real work; fake data keeps its intentionally diverse tags.", ""),
        ],
        0.05, 0.3,
    ),
]


# ------------------------------------------------------------------ run

def _delete_existing() -> None:
    from core.db import engine

    with engine.begin() as c:
        jobs = [r[0] for r in c.exec_driver_sql("select id from jobs where task like 'Build:%'").fetchall()]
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
        c.exec_driver_sql("delete from agents where name = 'builder'")
        print(f"  --fresh: removed {len(jobs)} Build: jobs + builder agent")


def main() -> None:
    fresh = "--fresh" in sys.argv[1:]
    token = call("POST", "/api/v1/users", body={"username": USERNAME})["token"]

    existing = call("GET", "/api/v1/jobs?limit=100", token)["jobs"]
    has = any(j["task"].startswith("Build:") for j in existing)
    if has and not fresh:
        print("ABORT: Build: jobs already exist — re-run with --fresh to replace them.")
        sys.exit(0)
    if has and fresh:
        _delete_existing()

    agent = call("POST", "/api/v1/agents", token,
                 {"name": "builder", "provider": "lmstudio", "model": "qwen3-8b", "tags": ["real", "build"]})

    now = datetime.now()
    seeded = []
    for task, ops, hours_ago, span in JOBS:
        job = call("POST", "/api/v1/jobs", token,
                   {"agent_id": agent["id"], "task": task, "repo": "dokkaebi (this repo)", "branch": "main",
                    "meta": {"real": True, "phase": "build", "builder": "qwen3-8b (LM Studio)"}})
        for op in ops:
            kind = op[0]
            if kind == "log":
                call("POST", f"/api/v1/jobs/{job['id']}/events", token,
                     {"job_id": job["id"], "type": op[1], "text": op[2]})
            elif kind == "artifact":
                call("POST", f"/api/v1/jobs/{job['id']}/events", token,
                     {"job_id": job["id"], "type": "artifact", "text": f"Artifact — {op[2]}", "data": {"diff": op[1]}})
            elif kind == "complete":
                call("POST", f"/api/v1/jobs/{job['id']}/complete", token,
                     {"summary_note": op[1], "diff": op[2]})
        seeded.append((task, job["id"], hours_ago, span))
        print(f"  seeded: {task}")

    # timestamps: true session window (oldest first → newest last), spread per span
    import core.models  # noqa: F401
    from core.db import SessionLocal
    from core import models as m
    from core.embeddings import _hash_embed
    from sqlalchemy import select

    with SessionLocal() as db:
        for task, job_id, hours_ago, span in seeded:
            end = now - timedelta(hours=hours_ago)
            base = end - timedelta(hours=span)
            events = list(db.scalars(select(m.Event).where(m.Event.job_id == job_id).order_by(m.Event.seq)))
            n = max(len(events), 2)
            for i, e in enumerate(events):
                e.created_at = base + (end - base) * (i / (n - 1)) if n > 1 else end
            for su in db.scalars(select(m.Summary).where(m.Summary.job_id == job_id)):
                su.created_at = end - timedelta(minutes=2)
            job = db.get(m.Job, job_id)
            job.created_at = base
            job.updated_at = end - timedelta(minutes=3)
            if job.status == "completed":
                job.finished_at = end
            for e in events:
                if e.embedding is None:
                    e.embedding, e.embedded_by = _hash_embed(e.text or ""), "local-hash"
        db.commit()
        print("  timestamps set (true session window) + events embedded")

    from worker import main as w

    while w.process_one():
        pass
    print("  worker queue drained")

    board = call("GET", "/api/v1/jobs?limit=100", token)["jobs"]
    print(f"\nBOARD for '{USERNAME}': {len(board)} jobs total")
    print(f"\nNOTE: the demo token was reissued — old browser sessions are logged out.")
    print(f"new token: {token}")
    for j in sorted(board, key=lambda x: x["updated_at"], reverse=True):
        tag = "real " if j["task"].startswith("Build:") else "fake " if j["task"].startswith("[FAKE]") else "story"
        print(f"  [{tag}] {j['status']:<10} {j['agent']['name']:<11} {j['task'][:60]}")


if __name__ == "__main__":
    main()
