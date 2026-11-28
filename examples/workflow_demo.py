"""Board demo: three jobs, three different workflows, one board.

Shows that Dokkaebi logs every kind of work — not just code:

  tracer  (debug)    — fix the flaky worker heartbeat; logs symptom,
                       blocked paths, root_cause, smoke_call (the canonical
                       debugging facts the card renders)
  scout   (research) — evaluate queue backpressure options; logs question,
                       sources, findings, confidence
  scribe  (writing)  — draft the failover runbook; logs draft, words, sections

All three are declared via `work_type` at job_create; the same stories would
be INFERRED identically from the data keys if the field were omitted — which
is exactly what the board card shows.

Run against a running gateway:
    python examples/workflow_demo.py            # http://localhost:8100
    python examples/workflow_demo.py http://host:port

Optionally set DOKKAEBI_TOKEN to act as an existing user (otherwise a demo
user is created).
"""

import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rest_client import Dokkaebi  # noqa: E402


def run_story(base_url: str) -> None:
    d = Dokkaebi(base_url)

    # -- user (per-user isolation: the demo lives in its own workspace) ----
    if os.environ.get("DOKKAEBI_TOKEN"):
        d.client.headers["X-Dokkaebi-Token"] = os.environ["DOKKAEBI_TOKEN"]
        username = d.me()["username"]
    else:
        user = d.create_user(f"workflows-{int(time.time())}")
        d.client.headers["X-Dokkaebi-Token"] = user["token"]
        username = user["username"]
    print(f"user '{username}' ready")

    # -- 1) DEBUG workflow -------------------------------------------------
    tracer = d.register_agent("tracer", provider="ollama", model="qwen3:8b")["id"]
    job = d.create_job(
        tracer,
        "Fix the flaky worker heartbeat in the gateway",
        work_type="debug",
    )["id"]
    print("\n1) debug — tracer")
    d.log(job, "Worker heartbeat drops every ~10 min under load; jobs stuck in 'processing'.", "note", {"symptom": "worker heartbeat drops under load"})
    d.log(job, "Reproduced: 12 workers, 3 drops in 8 minutes with the queue at 400 pending.", "progress")
    d.log(job, "Deadlock on the claim loop suspected — but the lock ordering looks clean.", "error", {"why_failed": "claim-loop deadlock theory", "blocked_paths": ["lock ordering", "reclaim interval"]})
    d.log(job, "It is the queue poll: SELECT ... FOR UPDATE with no timeout holds the row lock past the heartbeat window.", "progress", {"root_cause": "queue poll holds row lock past heartbeat window"})
    d.log(job, "Add a 5s statement timeout to the claim query; keep the reclaim sweep as the safety net.", "decision", {"why": "timeout bounds the lock hold; sweep already reclaims"})
    d.log(job, "20 min under load: 0 drops; 412 jobs processed.", "progress", {"smoke_call": "load-20min: 0 drops", "status": "verified"})
    d.log(job, "Heartbeat stable under load; claim query now bounded by a 5s timeout.", "system")
    d.status(job, progress=100, tokens_in=18400, tokens_out=6200, cost_usd=0.09)
    d.complete(job, "Root cause: unbounded claim lock. Fix verified under load.")
    print("   done: symptom → failed path → root_cause → fix → smoke_call")

    # -- 2) RESEARCH workflow ----------------------------------------------
    scout = d.register_agent("scout", provider="anthropic", model="claude-sonnet-4")["id"]
    job = d.create_job(
        scout,
        "Evaluate queue backpressure options for the digest pipeline",
        work_type="research",
    )["id"]
    print("\n2) research — scout")
    d.log(job, "Which backpressure strategy keeps ingestion <50 ms p99 while the digest chain is saturated?", "note", {"question": "backpressure strategy for digest pipeline"})
    d.log(job, "Surveyed: Redis Streams consumer groups, token bucket on the gateway, per-tenant fairness queues.", "progress", {"sources": 7})
    d.log(job, "Consumer groups + max-len on the stream is the standard fit; token bucket adds latency jitter; fairness queues are overkill for <50 tenants.", "progress", {"findings": 3, "confidence": "high"})
    d.log(job, "Recommend: consumer groups + stream max-len, with a per-tenant cap as a v2 knob.", "decision", {"confidence": "high"})
    d.log(job, "Recommendation written up: consumer groups + max-len, per-tenant cap deferred.", "system")
    d.status(job, progress=100, tokens_in=9200, tokens_out=4100, cost_usd=0.14)
    d.complete(job, "7 sources · 3 findings · confidence: high")
    print("   done: question → sources → findings → recommendation")

    # -- 3) WRITING workflow ------------------------------------------------
    scribe = d.register_agent("scribe", provider="openai", model="gpt-4o")["id"]
    job = d.create_job(
        scribe,
        "Write the operator runbook for Postgres failover",
        work_type="writing",
    )["id"]
    print("\n3) writing — scribe")
    d.log(job, "Draft 1: detection, decision matrix, manual failover steps.", "progress", {"draft": 1, "words": 860})
    d.log(job, "Reviewer asked for the rollback section and a 'what never to do' list.", "note")
    d.log(job, "Draft 2: added rollback, anti-patterns, and a 5-minute drill script.", "progress", {"draft": 2, "words": 1240, "sections": 9})
    d.log(job, "Runbook complete: 2 drafts, 1,240 words, 9 sections incl. rollback + drill script.", "system")
    d.status(job, progress=100, tokens_in=6800, tokens_out=5400, cost_usd=0.11)
    d.complete(job, "Draft 2 · 1,240 words · 9 sections")
    print("   done: draft 1 → feedback → draft 2")

    # -- summary -------------------------------------------------------------
    print("\nboard:")
    for j in d.jobs(limit=5)["jobs"]:
        print(f"  [{j['work_type']:<9}] {j['task'][:52]:<54} {j['outcome']}")
    print("\nopen the dashboard — the three cards read as three different kinds of work.")


if __name__ == "__main__":
    run_story(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8100")
