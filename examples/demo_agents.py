"""End-to-end demo: two agents, one job, one handoff, in-house code review.

  Agent A ("scout") starts the work, proposes code, runs low on context, and
  hands off with a context.md. A human reviews the code change and requests
  one change. Agent B ("finisher") resumes from context_get, reworks the code,
  gets it approved, and completes the job.

  HONESTY NOTE: the story content (events, diffs, context.md) is a canned
  scenario — the agent metadata is whatever you configure, and by default it
  names the local model that actually ran the build (Qwen 3.8 via LM Studio),
  not Claude/GPT. Set DOKKAEBI_DEMO_A_* / DOKKAEBI_DEMO_B_* if you want the
  board to display different provider tags (e.g. when demoing real Claude/OpenAI
  agents through the platform).

Run against a running gateway:
    python examples/demo_agents.py            # http://localhost:8100
    python examples/demo_agents.py http://host:port

Optionally set DOKKAEBI_TOKEN to act as an existing user (otherwise a demo
user is created).
"""

import json
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rest_client import Dokkaebi, DokkaebiError  # noqa: E402

DIFF_V1 = """--- a/src/http_client/retry.py
+++ b/src/http_client/retry.py
@@ -1,10 +1,24 @@
 import time
 from dataclasses import dataclass
 
+@dataclass
+class RetryPolicy:
+    max_retries: int = 5
+    base_delay: float = 0.5
+    max_delay: float = 30.0
+
+    def delay(self, attempt: int) -> float:
+        # exponential backoff, capped
+        return min(self.max_delay, self.base_delay * (2 ** attempt))
+
 def request_with_retry(send, *args, **kwargs):
-    for attempt in range(3):
+    policy = RetryPolicy()
+    for attempt in range(policy.max_retries):
         try:
             return send(*args, **kwargs)
         except TransientError:
-            time.sleep(1)
+            time.sleep(policy.delay(attempt))
     raise TransientError("gave up after retries")
"""

DIFF_V2 = """--- a/src/http_client/retry.py
+++ b/src/http_client/retry.py
@@ -1,6 +1,7 @@
+import random
 import time
 from dataclasses import dataclass
@@ -9,9 +10,12 @@ class RetryPolicy:
-    def delay(self, attempt: int) -> float:
-        # exponential backoff, capped
-        return min(self.max_delay, self.base_delay * (2 ** attempt))
+    def delay(self, attempt: int, rng: random.Random | None = None) -> float:
+        # full jitter (AWS-style): uniform(0, capped exponential)
+        cap = min(self.max_delay, self.base_delay * (2 ** attempt))
+        rng = rng or random
+        return rng.uniform(0, cap)
"""

CONTEXT_MD = """# Job Context — Add exponential backoff + jitter to the HTTP retry client

## Goal
Replace the fixed 1s sleep in request_with_retry with a proper RetryPolicy:
exponential backoff with full jitter, capped, configurable.

## Completed so far
- Added RetryPolicy dataclass (max_retries, base_delay, max_delay)
- request_with_retry now uses the policy
- 9/11 tests passing

## Key decisions
- Full-jitter exponential backoff (AWS-style) — better than equal jitter for thundering herd
- Capped at 30s to keep UX sane

## In progress / blocked
- 2 failing tests: test_delay_is_monotonic and test_delay_cap — the delay
  calculation needs jitter applied to the *sleep*, not the base delay
- Reviewer wants jitter injection (rng param) for testability

## Next steps for the next agent
1. Move jitter into RetryPolicy.delay via an injectable rng (see review comment)
2. Make the failing tests pass
3. Re-propose the diff for review
"""


def run_story(base_url: str) -> dict:
    d = Dokkaebi(base_url)
    story: dict = {}

    # -- user (per-user isolation: the demo lives in its own workspace) ----
    if os.environ.get("DOKKAEBI_TOKEN"):
        d.client.headers["X-Dokkaebi-Token"] = os.environ["DOKKAEBI_TOKEN"]
        username = d.me()["username"]
    else:
        user = d.create_user(f"alice-{int(time.time())}")
        d.client.headers["X-Dokkaebi-Token"] = user["token"]
        username = user["username"]
    print(f"1. user '{username}' ready")

    # -- two agents ---------------------------------------------------------
    # Honest defaults: the local builder model actually used for this build.
    # Override per-agent to display other provider tags on the board.
    a_prov, a_model = os.environ.get("DOKKAEBI_DEMO_A_PROVIDER", "lmstudio"), os.environ.get("DOKKAEBI_DEMO_A_MODEL", "qwen3-8b")
    b_prov, b_model = os.environ.get("DOKKAEBI_DEMO_B_PROVIDER", "lmstudio"), os.environ.get("DOKKAEBI_DEMO_B_MODEL", "qwen3-8b")
    scout = d.register_agent("scout", provider=a_prov, model=a_model)
    finisher = d.register_agent("finisher", provider=b_prov, model=b_model)
    print(f"2. agents: scout ({scout['provider']}:{scout['model']}), finisher ({finisher['provider']}:{finisher['model']})")

    # -- job ----------------------------------------------------------------
    job = d.create_job(
        scout["id"],
        "Add exponential backoff + jitter to the HTTP retry client",
        repo="acme/http-client",
        branch="main",
        base_sha="a1b2c3d",
    )
    job_id = job["id"]
    print(f"3. job started: {job['task']}")

    # -- agent A works, proposes code, then runs low on context -------------
    d.log(job_id, "Plan: add RetryPolicy(dataclass) and drive request_with_retry from it", type="decision")
    d.log(job_id, "Implemented RetryPolicy with capped exponential backoff", type="progress")
    d.log(job_id, "pytest tests/test_retry.py → 9 passed, 2 failed", type="tool_call")
    d.log(job_id, "Failing tests: delay must apply jitter to the sleep, not the base", type="error")
    change = d.propose_code(job_id, "Add RetryPolicy with capped exponential backoff", DIFF_V1, base_sha="a1b2c3d")
    d.status(job_id, progress=70, tokens_in=18200, tokens_out=4100, cost_usd=0.21)
    print(f"4. scout proposed code change {change['change_id']} (v1)")

    print("5. scout's context window is filling up — handoff with context.md")
    h = d.handoff(job_id, context_md=CONTEXT_MD, summary_note="jitter still missing; 2 tests red")
    story["handoff_v1"] = h

    # -- human review (in-house, no GitHub) ---------------------------------
    r = d.review(change["change_id"], "request_changes", "Apply jitter in delay() with an injectable rng so tests can pin it; keep the cap.")
    print(f"6. review → {r['status']}: 'Apply jitter in delay() with an injectable rng...'")

    # -- agent B resumes from the handoff ------------------------------------
    ctx = d.context(job_id, last_events=20)
    print(f"7. finisher resumed: snapshot v{ctx['snapshot_version']}, review state '{ctx['code_change']['status']}', {len(ctx['last_events'])} recent events")
    d.log(job_id, "Read CONTEXT.md + review comment. Moving jitter into delay(rng) and pinning it in tests", type="decision")
    d.log(job_id, "pytest tests/test_retry.py → 11 passed", type="tool_call")
    d.log(job_id, "All green. Re-proposing with full jitter + injectable rng", type="progress")
    change2 = d.propose_code(job_id, "RetryPolicy with full jitter + injectable rng", DIFF_V2)
    print(f"8. finisher re-proposed code change {change2['change_id']} (v2)")

    d.review(change2["change_id"], "approve", "Looks right — jitter is testable now. Ship it.")
    state = d.code_state(job_id)
    print(f"9. review → {state['code_change']['status']}")
    story["code_review"] = state["code_change"]["status"]

    # -- done ----------------------------------------------------------------
    d.complete(job_id, summary_note="11/11 tests green; retry client now backs off with full jitter")
    print("10. job completed")

    # give the digest worker a moment to upgrade the template digest (if a model is configured)
    time.sleep(2.0)
    board = d.jobs()["jobs"]
    j = next(x for x in board if x["id"] == job_id)
    story["board"] = {
        "status": j["status"],
        "progress": j["progress"],
        "headline": j["headline"],
        "digest_model": j["digest_model"],
        "agent": f"{j['agent']['name']} ({j['agent']['provider']}:{j['agent']['model']})",
        "user": j["user"],
    }
    story["search_check"] = d.search("jitter")["results"][:2]
    return story


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8100"
    print(f"== Dokkaebi demo against {base} ==\n")
    story = run_story(base)
    print("\n== BOARD (at a glance) ==")
    print(json.dumps(story["board"], indent=2, default=str))
    print("\n== search 'jitter' (attribution intact) ==")
    for row in story["search_check"]:
        print(f"  [{row['user']}/{row['agent']} {row['event']['type']}] {row['event']['text'][:80]}")


if __name__ == "__main__":
    main()
