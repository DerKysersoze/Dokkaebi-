"""Import native client transcripts into Dokkaebi (P5 — docs/session-capture.md, mapping in docs/transcript-importers.md).

Today: Claude Code JSONL sessions (`~/.claude/projects/<project>/<session>.jsonl`).
Each file becomes one job flagged `source: imported` through the SAME ingestion
path as MD work logs — user prompts and assistant turns become conversation
mirrors, tool calls/results become timeline events; re-importing an unchanged
file is a no-op, appended records import exactly their new entries.

Usage:
  python scripts/import_transcript.py FILE... [--format claude-code-jsonl|lm-studio-chat|chatgpt-export]
    --format     transcript flavor (default: claude-code-jsonl)
                 directories are scanned per format: *.jsonl / *.conversation.json /
                 conversations*.json; chatgpt-export also accepts a .zip and fans
                 out one import per conversation inside it
  env: DOKKAEBI_API (default http://127.0.0.1:8100) · DOKKAEBI_TOKEN or DOKKAEBI_USERNAME/--user

Exit code: 0 when every file imported, 1 when any failed.
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root

import httpx

from core.transcripts import DIRECTORY_GLOBS, FORMATS

API = os.environ.get("DOKKAEBI_API", "http://127.0.0.1:8100").rstrip("/")
DEFAULT_FORMAT = "claude-code-jsonl"


def call(method: str, path: str, token: str = "", body: dict | None = None) -> tuple[int, object]:
    r = httpx.request(
        method, API + path, json=body,
        headers={"X-Dokkaebi-Token": token, "content-type": "application/json"}, timeout=60,
    )
    try:
        data = r.json() if r.text else None
    except ValueError:
        data = r.text[:200]
    return r.status_code, data


def resolve_files(args: list[str], fmt: str) -> list[Path]:
    if fmt not in FORMATS:
        print(f"FAIL unknown format '{fmt}' — known: {', '.join(FORMATS)}")
        sys.exit(1)
    globs = DIRECTORY_GLOBS.get(fmt, ("*",))
    out: list[Path] = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            seen: set[Path] = set()
            hits: list[Path] = []
            for g in globs:
                for hit in sorted(p.rglob(g)):
                    if hit not in seen:
                        seen.add(hit)
                        hits.append(hit)
            out += hits
            if not hits:
                print(f"FAIL no files matching {' or '.join(globs)} under: {a}")
                sys.exit(1)
        elif p.exists():
            out.append(p)
        else:
            print(f"FAIL not found: {a}")
            sys.exit(1)
    return out


# ------------------------------------------------------------------ chatgpt-export fan-out

def iter_imports(path: Path, fmt: str) -> list[tuple[str, str]]:
    """(source_file label, raw text) pairs for one CLI argument. Most formats are
    1 file = 1 import; chatgpt-export fans out — an export zip / shard holds many
    conversations and each becomes its own job."""
    if fmt != "chatgpt-export":
        return [(str(path), path.read_text(encoding="utf-8", errors="replace"))]

    conv_files: list[Path] = []
    if path.suffix.lower() == ".zip":
        conv_files = _extract_chatgpt_conversations(path)
        if not conv_files:
            print(f"FAIL no conversations*.json found inside {path} (not a ChatGPT export?)")
            sys.exit(1)
    elif re.fullmatch(r".*conversations(?:-\d+)?\.json", path.name) or path.suffix.lower() == ".json":
        conv_files = [path]
    else:
        print(f"FAIL {path} — for chatgpt-export pass a .zip, an extracted folder, "
              f"or conversations*.json files")
        sys.exit(1)

    out: list[tuple[str, str]] = []
    for cf in conv_files:
        try:
            with open(cf, encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except ValueError as e:
            print(f"FAIL bad JSON in {cf}: {e}")
            sys.exit(1)
        items = data if isinstance(data, list) else [data]
        for i, item in enumerate(items):
            cid = ""
            if isinstance(item, dict):
                cid = str(item.get("conversation_id") or item.get("id") or "")[:120]
            label = f"{path.name}::{cid or i}" if path.suffix.lower() == ".zip" else (f"{str(cf)}::{cid or i}" if isinstance(data, list) else str(cf))
            out.append((label, json.dumps(item, ensure_ascii=False)))
    return out


def _extract_chatgpt_conversations(zip_path: Path) -> list[Path]:
    """Unpack the conversations*.json members of a ChatGPT export zip — one level
    of part-zip nesting (mid-2026 exports wrap Conversational__part-00N.zip). Media,
    HTML and traversal-looking paths are skipped; only conversation JSON is touched."""
    import tempfile
    import zipfile

    dest = Path(tempfile.mkdtemp(prefix="chatgpt-export-"))
    found: list[Path] = []

    def safe_names(zf, suffix_re: str) -> list[str]:
        return [
            n for n in zf.namelist()
            if re.fullmatch(suffix_re, n)
            and not Path(n).is_absolute()
            and not any(part == ".." for part in Path(n).parts)
        ]

    def scan(zf: zipfile.ZipFile) -> None:
        names = safe_names(zf, r"(?:[^/\\]+/)*conversations(?:-\d+)?\.json")
        for n in names:
            zf.extract(n, dest)
            found.append(dest / Path(n).name)
        if not names:  # maybe a wrapper around part-zips — one more level, bounded
            inner_dir = dest / "inner"
            inner_dir.mkdir(exist_ok=True)
            for n in safe_names(zf, r"(?:[^/\\]+/)*[^/\\]+\.zip")[:8]:
                zf.extract(n, inner_dir)
                found.extend(_extract_chatgpt_conversations(inner_dir / Path(n).name))

    try:
        with zipfile.ZipFile(zip_path) as zf:
            scan(zf)
    except (zipfile.BadZipFile, OSError) as e:
        print(f"FAIL cannot read zip {zip_path}: {e}")
        sys.exit(1)
    return found


def main() -> None:
    args = []
    fmt = DEFAULT_FORMAT
    i = 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == "--format":
            i += 1
            fmt = sys.argv[i]
        elif a == "--user":
            i += 1  # consumed below via the shared lookup
        else:
            args.append(a)
        i += 1

    user = os.environ.get("DOKKAEBI_USERNAME", "")
    if "--user" in sys.argv:
        user = sys.argv[sys.argv.index("--user") + 1]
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

    failures = 0
    for f in resolve_files(args, fmt):
        for source_label, content in iter_imports(f, fmt):
            code, body = call("POST", "/api/v1/transcripts", token,
                             {"format": fmt, "content": content, "source_file": source_label})
            if code in (200, 201):
                b = body or {}
                verb = "created" if b.get("created_job") else "resumed"
                print(
                    f"ok   {source_label} -> job {str(b.get('job_id', '?'))[:8]} ({verb}) "
                    f"imported={b.get('imported_events')} skipped_existing={b.get('skipped_existing')} "
                    f"status={b.get('status')}"
                )
            else:
                failures += 1
                print(f"FAIL {source_label} ({code}): {body}")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
