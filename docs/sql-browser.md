# SQL Browser — read-only database console (`/sql`)

> Status: **implemented 2026-11-24** (basics only, per request). phpMyAdmin-style
> review of raw data: a table list with row counts, a paginated table browser,
> and a SELECT-only query console with example queries.

## Concept

A standalone surface (like `/admin` — no folder rail) for reviewing the whole
database:

```
┌──────────────────┬──────────────────────────────────────────────────┐
│ tables · 14      │  [ Browse table │ Query console ]                │
│ ▸ agents     0   │  ┌────────────────────────────────────────────┐  │
│ ▸ events   214   │  │ id  | job_id | seq | type  | text          │  │
│ ▸ jobs      31   │  │ a1… | 9f…    | 1   | note  | …             │  │
│ ▸ users     2    │  └────────────────────────────────────────────┘  │
│   … (↻)         │  rows 1–50 of 214   per page [50]  ← prev / next → │
└──────────────────┴──────────────────────────────────────────────────┘
```

- **Browse** — click a table: column definitions (name · type · nullable),
  then rows with pagination (25/50/100/200/500 per page).
- **Query console** — one statement per run, a max-rows limit, a results
  grid with duration + truncation hint, and a **clickable examples list**
  (jobs newest-first, a job's event log, agent→jobs rollup, MCP sessions,
  token/cost rollup, rows-per-table).

## Security model (deliberately conservative)

| Gate | Where | Behavior |
|---|---|---|
| Admin tier | every route (`server/routers/sql.py`) | `users.is_admin` required → **403** otherwise. The console sees all workspaces by design, same rationale as deployment settings. |
| Read-only | `core/sqlbrowser._assert_select_only` | single statement, must start `SELECT`/`WITH`; keyword blocklist (DML/DDL/PRAGMA/ATTACH/transactions/`INTO`); multi-statement rejected. 400 with a clear message. |
| Bounded | both | row caps: 50 browse default / 100 query default, hard max **500** (`MAX_ROWS`); API validates `limit` (422 out of range). |
| No injection | browse path | table names validated against the `inspect(engine)` table set before any interpolation. |

The read-only gate is a **heuristic, not a SQL parser** (e.g. the word `set`
inside a string literal would trip it) — accepted trade-off: the threat model
is a trusted admin inspecting their own database, and erring safe is cheaper
than a false negative. No writes means no data-loss path from this page.

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/sql/tables` | name + row count + columns per table (internal `sqlite_*` / `alembic_version` skipped) |
| GET | `/api/v1/sql/tables/{name}?limit&offset` | column defs + a page of rows + `total` + `truncated` |
| POST | `/api/v1/sql/query` `{sql, limit}` | one validated SELECT → `columns`, `rows`, `rowcount`, `truncated`, `duration_ms` |

```bash
TOKEN=…   # X-Dokkaebi-Token, admin user
curl -H "X-Dokkaebi-Token: $TOKEN" localhost:8100/api/v1/sql/tables
curl -H "X-Dokkaebi-Token: $TOKEN" "localhost:8100/api/v1/sql/tables/jobs?limit=5"
curl -X POST -H "X-Dokkaebi-Token: $TOKEN" -H 'content-type: application/json' \
  -d '{"sql": "SELECT seq, type, text FROM events ORDER BY seq LIMIT 10"}' \
  localhost:8100/api/v1/sql/query
```

## Example queries (shipped in the UI)

```sql
SELECT id, task, status, work_type, project, progress, updated_at
FROM jobs ORDER BY updated_at DESC LIMIT 25;

SELECT seq, type, text, data, created_at
FROM events WHERE job_id = '<JOB_ID>' ORDER BY seq;

SELECT a.name, a.provider, a.model, COUNT(j.id) AS jobs
FROM agents a JOIN jobs j ON j.agent_id = a.id
GROUP BY a.id ORDER BY jobs DESC;

SELECT client_name, transport, tool_calls, errors, started_at
FROM mcp_sessions ORDER BY started_at DESC LIMIT 25;

SELECT task, status, tokens_in, tokens_out, cost_usd
FROM jobs ORDER BY cost_usd DESC LIMIT 25;
```

## Files

- `core/sqlbrowser.py` — the one place raw SQL touches the engine (list / browse / query + gate)
- `server/routers/sql.py` — routes + admin guard · registered in `server/main.py`
- `web/app/sql/page.tsx` — page shell · `web/components/sql/` — TablesPanel / BrowsePanel / QueryPanel / Grid
- `web/lib/api.ts` — client + types · `web/components/UserCluster.tsx` — 🗄 database link (admins)
- `tests/test_sql_browser.py` — 403 gate, list/browse shape + pagination, SELECT ok, readonly gate (11 rejections), limit bounds

## Notes / follow-ups (out of scope for basics)

- Per-user **scoped** mode (browse only your rows) — would need query rewrites.
- Writes via a second, explicitly-gated console (phpMyAdmin allows this) — intentionally not done.
- MCP tool exposure of the same endpoints (agents could then review their own logs raw).
- Stronger isolation if ever needed: run the console against a read-only DB role/connection.
