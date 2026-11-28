"""One-time backfill: derive the phase fingerprint for jobs created before
migration 0004 (docs/workflow-job-cards.md). Idempotent — existing
fingerprints are left untouched.

    python scripts/backfill_workflows.py
"""

import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sqlalchemy import select  # noqa: E402

from core import models as m  # noqa: E402
from core import workflows as wf  # noqa: E402
from core.db import Base, SessionLocal, engine  # noqa: E402

Base.metadata.create_all(engine)

with SessionLocal() as db:
    jobs = list(db.scalars(select(m.Job).order_by(m.Job.created_at)))
    done = 0
    for job in jobs:
        if job.fingerprint:
            continue
        events = list(db.scalars(select(m.Event).where(m.Event.job_id == job.id).order_by(m.Event.seq)))
        job.fingerprint = wf.fingerprint_from_events(events)
        done += 1
    db.commit()
    print(f"backfilled phase fingerprints for {done} of {len(jobs)} jobs")
    if jobs:
        sample = jobs[-1]
        print(f"sample ({sample.task[:48]}…): {sample.fingerprint}")
