"""One-command smoke test.

Starts the gateway in-process on a temp SQLite DB, then runs the full
two-agent handoff story over real HTTP (examples/demo_agents.py). No Docker,
no Postgres, no network needed.

    python scripts/smoke.py
"""

import json
import os
import pathlib
import sys
import tempfile
import threading
import time

_TMP = tempfile.mkdtemp(prefix="dokkaebi-smoke-")
os.environ["DOKKAEBI_DATABASE_URL"] = f"sqlite:///{pathlib.Path(_TMP) / 'smoke.db'}"
os.environ["DOKKAEBI_DIGEST_CHAIN"] = ""  # template digests only — never hits the network
os.environ.pop("DOKKAEBI_TOKEN", None)
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))

import uvicorn  # noqa: E402
import httpx  # noqa: E402

from server.main import app  # noqa: E402

PORT = 8199
BASE = f"http://127.0.0.1:{PORT}"

config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
server = uvicorn.Server(config)
threading.Thread(target=server.run, daemon=True).start()

for _ in range(100):
    try:
        if httpx.get(f"{BASE}/api/v1/healthz", timeout=1).status_code == 200:
            break
    except httpx.HTTPError:
        time.sleep(0.1)
else:
    sys.exit("gateway did not start")

from demo_agents import run_story  # noqa: E402

story = run_story(BASE)
assert story["code_review"] == "approved", story
assert story["board"]["status"] == "completed", story
assert story["board"]["headline"], "expected a digest headline"
assert story["search_check"], "expected search hits"

print("\n" + "=" * 60)
print("SMOKE OK — full lifecycle, handoff, in-house review, digests, search.")
print("=" * 60)
print(json.dumps({"board": story["board"]}, indent=2, default=str))
server.should_exit = True
