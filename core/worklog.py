"""MD work-log format (docs/md-worklog-format.md) — pure parsing: no I/O, no DB.

A work-log file is one agent session written as Markdown: a small frontmatter
header (identity + metadata) plus tagged entries that map onto the existing
event types. `core/service.import_worklog` normalizes parsed logs into jobs and
append-only events; the `events` table remains the system of record — this
module only turns text into structured entries, so it is unit-testable in
isolation.

Design notes
- Frontmatter is a minimal `key: value` subset (no YAML dependency).
- An entry MUST carry a bracketed tag (`## [progress] ...`). The tag decides
  the event type, so weak models cannot misclassify by accident; headings
  without a trailing `[tag]` are prose and are ignored.
- Timestamps are advisory: best-effort parsed, stored as claimed time on the
  event, but an unparseable one never rejects the file (ordering is document
  order — seq assignment at import).
- Entry identity for idempotent import is a content hash over
  (event type, role, text) — deliberately NOT the timestamp, so re-importing
  the same line with a reformatted time stays a no-op. Identical repeated lines
  inside one file are treated as duplicates (skip), not double-logged work.

Grammar (v1):
    ---                      # optional frontmatter; 'client' is required when present
    client: aider            #   → agent identity on the dashboard (name)
    ...                      #   see docs/md-worklog-format.md for all fields
    ---

    ## 2026-11-22 13:58 user     ← entry: optional timestamp + bracketed tag
    Why is my WebSocket dropping every minute?   (text until the next entry)

Tags: progress | decision | tool_call | artifact | error | handoff | note | system
      plus the P2 conversation mirrors `user` / `assistant` (→ `message` events,
      excluded from the workflow fingerprint exactly like live job_message turns).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone

# tag → (event type stored on the job timeline, role for message mirrors or None)
TAGS: dict[str, tuple[str, str | None]] = {
    "progress": ("progress", None),
    "decision": ("decision", None),
    "tool_call": ("tool_call", None),
    "artifact": ("artifact", None),
    "error": ("error", None),
    "handoff": ("handoff", None),
    "note": ("note", None),
    "system": ("system", None),
    # P2 conversation mirrors (docs/session-capture.md): land as `message` events.
    "user": ("message", "user"),
    "assistant": ("message", "assistant"),
}

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(?P<content>.*)$")


class WorklogError(ValueError):
    """Bad work-log grammar. `line` is the 1-based offending line (None for
    document-level problems) so import errors point at exactly what to fix."""

    def __init__(self, message: str, line: int | None = None):
        self.line = line
        super().__init__(f"{message} (near line {line})" if line else message)


@dataclass(frozen=True)
class Entry:
    """One parsed work-log entry, in document order."""

    line: int                      # 1-based line of the heading
    ts_raw: str | None             # timestamp as written (advisory)
    ts: datetime | None            # parsed (UTC), or None when unparseable/absent
    tag: str                       # the bracketed tag, lowercased
    event_type: str                # TAGS[tag][0] — one of EVENT_TYPES
    role: str | None               # "user" | "assistant" for message mirrors
    text: str                      # entry body (stripped; may be empty → skipped at import)
    salt: str = ""                 # per-occurrence identity (transcripts); empty on the MD path
    data: dict | None = None       # extra event-data keys (e.g. transcript tool args)

    @property
    def hash(self) -> str:
        return entry_hash(self.event_type, self.role, self.text, self.salt)


@dataclass(frozen=True)
class ParsedWorklog:
    frontmatter: dict[str, str]
    entries: tuple[Entry, ...]


def parse_worklog(text: str) -> ParsedWorklog:
    """Parse a full work-log document. Raises WorklogError with the offending
    line for grammar violations; prose (untagged headings, intro paragraphs) is
    ignored by design."""
    if text is None or not text.strip():
        raise WorklogError("empty work log — nothing to import")
    fm, body = _split_frontmatter(text)
    return parse_entries_from_lines(body, frontmatter=fm)


def parse_entries_from_lines(body: str, frontmatter: dict[str, str] | None = None) -> ParsedWorklog:
    """Shared entry scan (MD body lines). Transcript parsers build their own
    frontmatter and feed pre-structured entries via `ParsedWorklog` directly;
    this helper exists so the MD path stays a single implementation."""
    fm = dict(frontmatter or {})
    entries: list[Entry] = []
    lines = body.splitlines()

    i = 0
    n = len(lines)
    while i < n:
        m = _HEADING_RE.match(lines[i])
        tag, ts_raw = (_split_heading(m.group("content").strip(), i + 1) if m else (None, None))
        if tag is None:
            i += 1          # prose line or untagged heading — ignored by design
            continue

        event_type, role = TAGS[tag]
        collected: list[str] = []
        j = i + 1
        while j < n:
            nxt = _HEADING_RE.match(lines[j])
            if nxt is not None and (_split_heading(nxt.group("content").strip(), j + 1)[0] is not None):
                break       # next tagged entry starts here (bad tags raise inside)
            collected.append(lines[j])
            j += 1
        text_ = "\n".join(collected).strip()

        ts_raw_s = ts_raw.strip() if ts_raw else None
        entries.append(Entry(i + 1, ts_raw_s, _parse_ts(ts_raw_s), tag.lower(), event_type, role, text_))
        i = j
    return ParsedWorklog(fm, tuple(entries))


def entry_hash(event_type: str, role: str | None, text: str, salt: str = "") -> str:
    """Stable identity of one logical entry — content only (timestamp excluded
    on purpose; see module docstring). `salt` distinguishes legitimate repeats
    in transcripts (same tool called twice); empty salt keeps the P3 MD hash
    byte-identical, so previously imported jobs still re-import as no-ops."""
    base = f"{event_type}\x00{role or ''}\x00{text}"
    if salt:
        base += f"\x00{salt}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def derive_session_id(session_id: str | None, source_file: str) -> str:
    """Stable identity that lets a re-import find the same job. Explicit
    frontmatter `session_id` wins; otherwise a short hash of the file name/path
    the client reported (same file → same id, on any machine)."""
    sid = (session_id or "").strip()[:120]
    if sid:
        return sid
    src = (source_file or "").strip()
    if src:
        return hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]
    raise WorklogError(
        "no stable identity — set 'session_id' in the frontmatter, "
        "or pass the work-log file name/path at import time"
    )


# ------------------------------------------------------------------ internals

def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            end = i
            break
    if end is None:
        raise WorklogError("frontmatter opened with '---' but never closed (expected a closing '---')")
    fm: dict[str, str] = {}
    for ln in range(1, end):
        raw = lines[ln].strip()
        if not raw or raw.startswith("#"):      # blanks + comments are fine
            continue
        if ":" not in raw:
            raise WorklogError(f"frontmatter line is not 'key: value': {raw!r}", ln + 1)
        k, v = raw.split(":", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        key = k.strip().lower()
        if not key:
            raise WorklogError("frontmatter line has an empty key", ln + 1)
        fm[key] = v
    return fm, "\n".join(lines[end + 1 :])


def _split_heading(content: str | None, line: int) -> tuple[str | None, str | None]:
    """`'2026-11-22 13:58 [progress]' → ('progress', '2026-11-22 13:58')`;
    `'[decision]' → ('decision', None)`; anything without a trailing bracketed
    tag is not an entry (returns (None, None)). A bad tag raises with the line."""
    if not content:
        return None, None
    pos = content.rfind("[")
    if pos == -1 or not content.endswith("]"):
        return None, None
    tag = content[pos + 1 : -1].strip().lower()
    if tag not in TAGS:
        raise WorklogError(f"unknown entry tag '[{tag}]' — valid tags: {', '.join(TAGS)}", line)
    ts_raw = content[:pos].strip() or None
    return tag, ts_raw


def _parse_ts(raw: str | None) -> datetime | None:
    """Best-effort parse; naive values are assumed UTC. Never raises — the
    timestamp is advisory metadata (see module docstring)."""
    if not raw:
        return None
    s = raw.strip().replace(" ", "T", 1) if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}", raw) else raw.strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
