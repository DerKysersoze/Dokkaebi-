"""Server-side skill/MD serving (docs/skill-serving-plan.md).

The rules MD has ONE canonical seed file (`settings.skill_md_path`,
`docs/skill/dokkaebi-skill.md`). Once an admin saves a revision from the admin
console, the DB is the source of truth — DB-first, file-fallback — and the file
becomes the SEED / reset source only (a "reset" appends the file's content as a
new revision; history is never deleted).

Serving tiers (all read the same functions here — one source of truth):
  1. INSTRUCTIONS bootstrap (dokkaebi_mcp/instance.py) — always in context at
     connect; points the model at tier 2/3.
  2. resource dokkaebi://skill.md (+ dokkaebi://skill/version) — full MD,
     read per call, so an admin edit is live on the next call (no restart).
  3. tool get_skill_md — universal fallback (tools reach every client).

Consumers: dokkaebi_mcp/tools/skill.py · server/routers/admin.py
· web/components/admin/SkillRulesPanel.tsx
"""

from __future__ import annotations

import os
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .common import ServiceError
from .config import settings

# Flat `key: value` frontmatter between leading --- markers (no external YAML
# dependency — the MD frontmatter is deliberately a flat subset).
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)


def _repo_root() -> str:
    """core/ lives in <root>/core — the seed MD is <root>/docs/skill/… .
    Resolving from the package location (not CWD) means the API, the MCP
    server, the worker, and the tests all read the same file."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _file_path() -> str:
    p = settings.skill_md_path
    return p if os.path.isabs(p) else os.path.join(_repo_root(), p)


def read_seed_md() -> str:
    """The canonical seed file, with readable errors — a bad file must never
    crash the server (it degrades to a 4xx the model/admin can act on)."""
    path = _file_path()
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        raise ServiceError(404, f"rules MD not found at {path} — restore docs/skill/dokkaebi-skill.md") from None
    except OSError as e:
        raise ServiceError(500, f"rules MD unreadable at {path}: {e}") from None
    if len(raw) > settings.skill_md_max_bytes:
        raise ServiceError(413, f"rules MD is {len(raw):,} bytes — max {settings.skill_md_max_bytes:,} (DOKKAEBI_SKILL_MD_MAX_BYTES)")
    return raw.decode("utf-8", errors="replace")


def parse_frontmatter(md: str) -> dict:
    """Flat `key: value` frontmatter → dict ({} when absent)."""
    out: dict[str, str] = {}
    fm = FRONTMATTER_RE.match(md)
    if not fm:
        return out
    for line in fm.group(1).splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            k = k.strip()
            if k:
                out[k] = v.strip()
    return out


def _rev_view(r: m.SkillRuleRevision) -> dict:
    fm = parse_frontmatter(r.content_md)
    return {
        "version": fm.get("version", ""),
        "revision": r.version,
        "updated": r.created_at.isoformat() if r.created_at else "",
        "updated_by": r.actor,
        "action": r.action,
        "size": len(r.content_md),
    }


def _full_view(r: m.SkillRuleRevision) -> dict:
    v = _rev_view(r)
    v["content"] = r.content_md
    return v


def get_skill_md(db: Session) -> dict:
    """Current rules — DB-first (latest revision), file-fallback (the seed).
    Read per call (deliberately uncached): an admin edit is live on the next
    call, with no server restart. Response:
    {version, revision, updated, updated_by, action, size, content, source}.
    `source` = "db" (a revision exists) or "file" (seed fallback)."""
    latest = db.scalar(select(m.SkillRuleRevision).order_by(m.SkillRuleRevision.version.desc()))
    if latest is not None:
        v = _full_view(latest)
        v["source"] = "db"
        return v
    content = read_seed_md()
    return {
        **{
            "version": parse_frontmatter(content).get("version", ""),
            "revision": 0,
            "updated": "",
            "updated_by": "",
            "action": "seed",
            "size": len(content),
            "content": content,
        },
        "source": "file",
    }


def save_rule(db: Session, user, content_md: str, *, action_override: str | None = None) -> dict:
    """Append a new rules revision (admin console). `user` is duck-typed —
    m.User on the MCP path, AuthUser on the REST path — both expose .username.
    action = "created" on the very first revision, "updated" afterwards;
    `action_override` pins it (reset_to_seed passes "reset")."""
    content = (content_md or "").strip()
    if len(content) < 40:
        raise ServiceError(422, "rules MD is too small to be a protocol document (min 40 chars)")
    if len(content.encode("utf-8")) > settings.skill_md_max_bytes:
        raise ServiceError(413, f"rules MD is too large — max {settings.skill_md_max_bytes:,} bytes")
    next_version = (db.scalar(select(func.max(m.SkillRuleRevision.version))) or 0) + 1
    rev = m.SkillRuleRevision(
        version=next_version,
        content_md=content,
        version_label=parse_frontmatter(content).get("version", ""),
        action=action_override or ("created" if next_version == 1 else "updated"),
        actor=user.username,
    )
    db.add(rev)
    db.flush()
    v = _full_view(rev)
    v["source"] = "db"
    return v


def reset_to_seed(db: Session, user) -> dict:
    """Re-adopt the repo seed file as a NEW revision (append-only — the history
    before the reset stays intact)."""
    return save_rule(db, user, read_seed_md(), action_override="reset")


def list_revisions(db: Session, limit: int = 20) -> list[dict]:
    """History, newest first (the audit trail)."""
    limit = max(1, min(int(limit), 100))
    rows = db.scalars(
        select(m.SkillRuleRevision).order_by(m.SkillRuleRevision.version.desc()).limit(limit)
    ).all()
    return [_rev_view(r) for r in rows]
