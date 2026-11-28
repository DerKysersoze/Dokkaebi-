"""Import MD work-log files into Dokkaebi (P3 — docs/session-capture.md, format in docs/md-worklog-format.md).

The no-MCP path: clients that can write a file but not call tools (Aider, plain
Ollama harnesses, ChatGPT-style artifact environments) drop their session at e.g.
`.dokkaebi/sessions/<id>.md`; this script reads it and posts the content to
`POST /api/v1/worklogs`, so the session lands on the dashboard as a job flagged
`source: imported`.

Idempotent per entry — re-running on an unchanged file is a no-op; lines added to
the file import exactly those new events. Safe to wire into any "on stop" hook or
cron; it only ever appends.

Usage:
  python scripts/import_worklog.py FILE...           # one or more .md files (or dirs — *.md found recursively)
    --user NAME        workspace to log in as (default: $DOKKAEBI_USERNAME, else 'demo')
                       not needed when DOKKAEBI_TOKEN is set
  env: DOKKAEBI_API (default http://127.0.0.1:8100) · DOKKAEBI_TOKEN · DOKKAEBI_USERNAME

Exit code: 0 when every file imported, 1 when any failed.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root

import httpx

API = os.environ.get("DOKKAEBI_API", "http://127.0.0.1:8100").rstrip("/")


def call(method: str, path: str, token: str = "", body: dict | None = None) -> tuple[int, object]:
    r = httpx.request(
        method, API + path, json=body,
        headers={"X-Dokkaebi-Token": token, "content-type": "application/json"}, timeout=30,
    )
    try:
        data = r.json() if r.text else None
    except ValueError:
        data = r.text[:200]
    return r.status_code, data


def resolve_files(args: list[str]) -> list[Path]:
    out: list[Path] = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            out += sorted(p.rglob("*.md"))
        elif p.exists():
            out.append(p)
        else:
            print(f"FAIL not found: {a}")
            sys.exit(1)
    return out


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    user = os.environ.get("DOKKAEBI_USERNAME", "")
    if "--user" in sys.argv:
        i = sys.argv.index("--user")
        user = sys.argv[i + 1]
    if not args:
        print(__doc__)
        sys.exit(1)

    token = os.environ.get("DOKKAEBI_TOKEN", "")
    if not token:
        username = (user or "demo").strip()
        code, body = call("POST", "/api/v1/users", body={"username": username})
        if code != 201:
            print(f"FAIL login as '{username}' ({code}): {body}")
            sys.exit(1)
        token = (body or {}).get("token", "")

    files = resolve_files(args)
    failures = 0
    for f in files:
        content = f.read_text(encoding="utf-8", errors="replace")
        code, body = call("POST", "/api/v1/worklogs", token, {"content": content, "source_file": str(f)})
        if code in (200, 201):
            b = body or {}
            verb = "created" if b.get("created_job") else "resumed"
            print(
                f"ok   {f} -> job {str(b.get('job_id', '?'))[:8]} ({verb}) "
                f"imported={b.get('imported_events')} skipped_existing={b.get('skipped_existing')} "
                f"status={b.get('status')}"
            )
        else:
            failures += 1
            print(f"FAIL {f} ({code}): {body}")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
