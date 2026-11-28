"""Seed ONE active `data`-workflow job for the card mockups (phase 4).

Unlike workflow_demo.py (which completes every story), this leaves the job
ACTIVE mid-pipeline so the board/mockups can show an in-progress card:
partial facts, a live progress bar, no result phase yet.

Idempotent-ish: it searches for the task first and skips if already present.
    python examples/seed_data_job.py            # http://localhost:8100
"""

import os
import sys

if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rest_client import Dokkaebi  # noqa: E402

TASK = "Build the nightly usage rollup from raw event logs into usage_daily"


def main(base_url: str) -> None:
    d = Dokkaebi(base_url)
    if os.environ.get("DOKKAEBI_TOKEN"):
        d.client.headers["X-Dokkaebi-Token"] = os.environ["DOKKAEBI_TOKEN"]
        username = d.me()["username"]
    else:
        raise SystemExit("set DOKKAEBI_TOKEN (seed targets an existing workspace)")
    print(f"workspace '{username}'")

    # skip if already seeded
    for j in d.jobs(limit=50)["jobs"]:
        if j["task"].strip() == TASK and j["status"] == "active":
            print("already present and active — nothing to do:", j["id"])
            return

    quarry = d.register_agent("quarry", provider="lmstudio", model="qwen3-8b")["id"]
    job = d.create_job(
        quarry,
        TASK,
        work_type="data",
    )["id"]
    print("\ndata — quarry (left ACTIVE on purpose)")
    d.log(job, "Source: events table. Last rollup ran 02:00 UTC; building the nightly usage_daily.", "note", {"dataset": "events"})
    d.log(job, "Extracted 184,203 rows across 6 source tables into the staging area.", "progress", {"rows": 184203})
    d.log(job, "Two tenants have clock skew >5m — their event timestamps need a UTC floor before grouping by day.", "error", {"blocked_paths": ["clock skew normalization"]})
    d.log(job, "Floor skewed timestamps to the hour bucket; verified 96 daily buckets line up with calendar days.", "progress", {"rows": 184203, "metrics": "buckets=96"})
    d.status(job, progress=55, tokens_in=7100, tokens_out=2900, cost_usd=0.06)
    print("   active at 55%: dataset → rows → (blocker) → metrics — no result phase yet")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8100")
