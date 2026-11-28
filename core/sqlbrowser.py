"""Read-only SQL browser (phpMyAdmin-style, basics) — the ONE place raw SQL
touches the engine.

Routes (server/routers/sql.py) gate this on the admin tier; this module is
the single source for what the console may do:

  - sql_list_tables   — every table with its row count + columns
  - sql_browse_table  — one table: column defs, a page of rows, the total
  - sql_run_query     — ONE validated SELECT (or WITH … SELECT)

Safety model (deliberately conservative — this is a "basics" console):

  * Table names are always validated against the inspected table set before
    any interpolation → no injection via the browse path.
  * Console queries must be a single statement starting with SELECT or WITH.
    A keyword blocklist rejects anything mutating or meta (DML, DDL,
    PRAGMA, ATTACH, transaction control, SELECT … INTO). The gate is a
    heuristic, not a full SQL parser — the threat model is a trusted admin
    reviewing their own database, which matches phpMyAdmin's spirit.
  * Responses are bounded (MAX_ROWS) so one query can't blow up the UI.

Dialect-agnostic by construction: `inspect()` + `COUNT(*)` + `LIMIT/OFFSET`
behave the same on SQLite and Postgres.
"""

import re
import time

from sqlalchemy import inspect, text

from .db import engine
from .common import ServiceError

MAX_ROWS = 500          # hard cap on any single response
DEFAULT_LIMIT = 50      # browse-page default

# Bookkeeping / internal tables — noise in the browser, never data of interest.
_SKIP_TABLES = {"alembic_version"}
_SKIP_PREFIX = "sqlite_"

# Read-only gate: anything matching a word boundary here is rejected.
# (False positives are possible — e.g. the word inside a string literal — and
# deliberately accepted: this is a security boundary, err safe.)
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|truncate|replace|merge|"
    r"grant|revoke|pragma|attach|detach|vacuum|reindex|"
    r"begin|commit|rollback|savepoint|call|set|into)\b",
    re.IGNORECASE,
)
_LEADING = re.compile(r"^\s*([A-Za-z]+)")


def _known_tables() -> list[str]:
    """The browseable table set — also the whitelist for name validation."""
    names = inspect(engine).get_table_names()
    return sorted(
        t for t in names
        if t not in _SKIP_TABLES and not t.startswith(_SKIP_PREFIX)
    )


def _columns_of(name: str) -> list[dict]:
    out = []
    for c in inspect(engine).get_columns(name):
        out.append({
            "name": c["name"],
            "type": str(c["type"]),
            "nullable": bool(c.get("nullable", True)),
        })
    return out


def _count(db, name: str) -> int:
    return int(db.scalar(text(f'SELECT COUNT(*) FROM "{name}"')) or 0)


def sql_list_tables(db) -> list[dict]:
    """Every table: name, row count, columns. One COUNT(*) per table — fine
    at this DB's size, and it's what the browser's left rail shows."""
    return [
        {"name": name, "rows": _count(db, name), "columns": _columns_of(name)}
        for name in _known_tables()
    ]


def sql_browse_table(db, name: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> dict:
    """One page of one table. `name` must be a real table (404 otherwise)."""
    if name not in _known_tables():
        raise ServiceError(404, f"table not found: {name!r}")
    limit = max(1, min(int(limit), MAX_ROWS))
    offset = max(0, int(offset))
    total = _count(db, name)
    res = db.execute(
        text(f'SELECT * FROM "{name}" LIMIT :lim OFFSET :off'),
        {"lim": limit, "off": offset},
    )
    keys = list(res.keys())
    rows = [dict(zip(keys, r)) for r in res.fetchall()]
    return {
        "table": name,
        "columns": _columns_of(name),
        "rows": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "truncated": (offset + len(rows)) < total,
    }


def _assert_select_only(sql: str) -> str:
    """The read-only gate. Returns the cleaned single statement to run."""
    s = (sql or "").strip()
    while s.endswith(";"):
        s = s[:-1].rstrip()
    if not s:
        raise ServiceError(400, "empty query")
    if ";" in s:
        raise ServiceError(400, "one statement per query — multiple statements are not allowed")
    head = _LEADING.match(s)
    if head is None or head.group(1).lower() not in ("select", "with"):
        raise ServiceError(400, "read-only console — only SELECT (or WITH … SELECT) queries are allowed")
    hit = _FORBIDDEN.search(s)
    if hit:
        raise ServiceError(400, f"{hit.group(1).upper()} is not allowed in the read-only console")
    return s


def sql_run_query(db, sql: str, limit: int = 100) -> dict:
    """Run ONE validated SELECT and return its result set (bounded)."""
    s = _assert_select_only(sql)
    limit = max(1, min(int(limit), MAX_ROWS))
    had_limit = re.search(r"\blimit\s+\d+", s, re.IGNORECASE) is not None
    if not had_limit:
        s = f"{s}\nLIMIT {limit}"
    t0 = time.perf_counter()
    res = db.execute(text(s))
    duration_ms = int((time.perf_counter() - t0) * 1000)
    keys = list(res.keys())
    rows = [dict(zip(keys, r)) for r in res.fetchall()]
    return {
        "columns": keys,
        "rows": rows,
        "rowcount": len(rows),
        # hit our cap and the user didn't set their own → there may be more
        "truncated": (not had_limit) and len(rows) >= limit,
        "duration_ms": duration_ms,
    }
