"""Dokkaebi Gateway — REST API + live WebSocket feed.

Stateless by design: auth is a bearer user-token, all state lives in the
database, so N copies run behind a load balancer when you outgrow one.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from core import models as m
from core import service
from core.config import settings
from core.db import Base, SessionLocal, engine, ensure_jobs_surface

# Routers — one APIRouter per domain; handler function names are unchanged so the
# OpenAPI contract (paths, methods, operationIds) is identical to the pre-split app.
from server.routers import admin as _admin_router
from server.routers import code_review as _code_review_router
from server.routers import gateway as _gateway_router
from server.routers import harness as _harness_router
from server.routers import imports as _imports_router
from server.routers import jobs as _jobs_router
from server.routers import projects as _projects_router
from server.routers import reporting as _reporting_router
from server.routers import meta as _meta_router
from server.routers import oauth as _oauth_router
from server.routers import search as _search_router
from server.routers import sessions as _sessions_router
from server.routers import sql as _sql_router
from server.routers import users as _users_router
from server.routers import ws as _ws_router


def _backfill_tokens() -> None:
    """One-time migration: give every legacy user a `tokens` row for their
    current key_hash so tokens issued before multi-token auth keep working."""
    with SessionLocal() as db:
        for user in db.scalars(select(m.User)):
            if not user.key_hash:  # cleared by a token purge — nothing to backfill
                continue
            exists = db.scalar(
                select(m.Token.id).where(m.Token.user_id == user.id, m.Token.key_hash == user.key_hash)
            )
            if exists is None:
                db.add(m.Token(user_id=user.id, key_hash=user.key_hash))
        db.commit()


def _migrate_auth_redesign() -> None:
    """users.key_hash → NULLABLE (docs/auth-redesign-plan.md §5.6): the column
    is no longer WRITTEN (the auth fallback + legacy sync were removed
    2026-11-29), but EXISTING SQLite tables still carry the old NOT NULL
    constraint — create_all never alters existing tables, so a fresh user
    insert would fail (caught by the 2026-11-29 build-pass smoke test).

    Idempotent: a no-op on fresh DBs (create_all already made it nullable) and
    once applied. Postgres drops the constraint in place. SQLite can't change
    nullability in place — the table is rebuilt (the alembic "12-step"),
    preserving every existing column/index. Formal record: migration 0013."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    cols = insp.get_columns("users")
    kh = next((c for c in cols if c["name"] == "key_hash"), None)
    if kh is None or kh.get("nullable", True):
        return  # fresh DB or already migrated
    if engine.dialect.name != "sqlite":
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ALTER COLUMN key_hash DROP NOT NULL"))
        return

    def _col_sql(c: dict) -> str:
        name, typ = f'"{c["name"]}"', str(c["type"])
        sql = f"{name} {typ}" + ("" if c["name"] == "key_hash" or c.get("nullable") else " NOT NULL")
        if c.get("default"):
            sql += f" DEFAULT {c['default']}"
        return sql

    idxs = [ix for ix in insp.get_indexes("users") if "autoindex" not in ix["name"]]
    names = ", ".join(f'"{c["name"]}"' for c in cols)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users_mig0013 (" + ", ".join(_col_sql(c) for c in cols) + ", PRIMARY KEY (\"id\"))"))
        conn.execute(text(f"INSERT INTO users_mig0013 ({names}) SELECT {names} FROM users"))
        conn.execute(text("DROP TABLE users"))  # allowed in SQLite even with FK children (tokens, …)
        conn.execute(text("ALTER TABLE users_mig0013 RENAME TO users"))
        for ix in idxs:
            col_list = ", ".join(f'"{c}"' for c in ix["column_names"])
            kw = "UNIQUE " if ix.get("unique") else ""
            conn.execute(text(f'CREATE {kw}INDEX IF NOT EXISTS "{ix["name"]}" ON users ({col_list})'))


def _seed_projects() -> None:
    """Project-Swarm (docs/project-swarm.md): give every existing folder a
    `projects` row owned by its user. Idempotent — the live schema path is
    create_all at startup (as with 0008); the alembic record is 0009."""
    with SessionLocal() as db:
        existing = {
            (owner_id, name) for owner_id, name in db.execute(select(m.Project.owner_id, m.Project.name)).all()
        }
        wanted: set[tuple[str, str]] = set()
        for j in db.scalars(select(m.Job)):
            name = (j.project or "").strip()
            if name and name.lower() != "unsorted":
                wanted.add((j.user_id, name))
        for owner_id, name in sorted(wanted - existing):
            db.add(m.Project(owner_id=owner_id, name=name, created_by="imported"))
        db.commit()


def _migrate_swarm_v2() -> None:
    """Swarm v2 (docs/swarm-v2.md P1): add columns to EXISTING tables.
    create_all only creates missing tables — it never alters existing ones — so
    each new column gets an idempotent ADD COLUMN (sqlite: PRAGMA-checked;
    postgres: ADD COLUMN IF NOT EXISTS). The new job_links table itself comes
    from create_all. Safe to run on every start; a no-op once applied."""
    from sqlalchemy import inspect, text

    dialect = engine.dialect.name
    dt = "DATETIME" if dialect == "sqlite" else "TIMESTAMP"
    bool_default = "0" if dialect == "sqlite" else "FALSE"
    wanted: dict[str, list[tuple[str, str]]] = {
        "projects": [
            ("kind", "VARCHAR(16) DEFAULT 'project'"),
            ("archived", f"BOOLEAN DEFAULT {bool_default}"),
            ("archived_by", "VARCHAR(64)"),
            ("archived_at", dt),
            ("delivered", f"BOOLEAN DEFAULT {bool_default}"),
            ("delivered_by", "VARCHAR(64)"),
            ("delivered_at", dt),
            ("undelivered_by", "VARCHAR(64)"),
            ("undelivered_at", dt),
            ("undelivered_reason", "TEXT"),
            ("merged_into", "VARCHAR(120)"),
            ("merged_at", dt),
            ("merged_by", "VARCHAR(64)"),
            ("rename_history", "JSON"),
        ],
        "project_summaries": [
            ("range_from", dt),
            ("range_to", dt),
        ],
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, coltype in cols:
                if name in existing:
                    continue
                if dialect == "sqlite":
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {coltype}"))
                else:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {coltype}"))


def _migrate_token_subjects() -> None:
    """Tokens: subject_type / subject_id / expires_at (one-live-token model +
    Option B agent tokens). create_all only creates MISSING tables — the existing
    `tokens` table gets idempotent ADD COLUMN (same pattern as _migrate_swarm_v2),
    plus the expires_at index. New `agent_credentials` table comes from create_all.
    Safe on every start; a no-op once applied."""
    from sqlalchemy import inspect, text

    dialect = engine.dialect.name
    dt = "DATETIME" if dialect == "sqlite" else "TIMESTAMP"
    wanted = {
        "tokens": [
            ("subject_type", "VARCHAR(16) NOT NULL DEFAULT 'user'"),
            ("subject_id", "VARCHAR(36)"),
            ("expires_at", dt),
        ],
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, coltype in cols:
                if name in existing:
                    continue
                if dialect == "sqlite":
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {coltype}"))
                else:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {coltype}"))
        if dialect == "sqlite":
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tokens_expires_at ON tokens (expires_at)"))
        elif "ix_tokens_expires_at" not in {ix["name"] for ix in insp.get_indexes("tokens")}:
            conn.execute(text("CREATE INDEX ix_tokens_expires_at ON tokens (expires_at)"))


def _migrate_invite_auth() -> None:
    """users.password_hash + users.must_change_password (invite-code auth,
    docs/mockups/invite-codes/README.md). create_all only creates MISSING
    tables — the existing `users` table gets idempotent ADD COLUMN (same
    pattern as _migrate_token_subjects). The new `invite_codes` table comes
    from create_all. Safe on every start; a no-op once applied."""
    from sqlalchemy import inspect, text

    dialect = engine.dialect.name
    wanted = {
        "users": [
            ("password_hash", "VARCHAR(255)"),
            ("must_change_password", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, coltype in cols:
                if name in existing:
                    continue
                if dialect == "sqlite":
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {coltype}"))
                else:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {coltype}"))


def _seed_bootstrap_admin() -> None:
    """Guarantee the `admin`/`admin` bootstrap workspace (is_admin,
    must_change_password until the first change). Idempotent — a no-op once
    the account exists. The token auto-issued at creation is purged so the
    one-live-token 409 rule cannot lock the admin out of their first login."""
    from core import invites

    with SessionLocal() as db:
        invites.bootstrap_admin(db)
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    _migrate_swarm_v2()
    _migrate_token_subjects()
    _migrate_invite_auth()
    _migrate_auth_redesign()
    ensure_jobs_surface()  # reporting surface (docs/reporting-area-plan.md §3) — migration 0015
    _backfill_tokens()
    _seed_projects()
    _seed_bootstrap_admin()
    yield


app = FastAPI(
    title="Dokkaebi — Agentic Work Observatory",
    version="0.1.0",
    description=(
        "Centralized MCP + observability for agent work across Claude, OpenAI, "
        "and open-source models."
    ),
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(service.ServiceError)
async def service_error_handler(_: object, exc: service.ServiceError) -> JSONResponse:
    """Map domain errors (401/403/404/409) to HTTP on every route."""
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


app.include_router(_meta_router.router)
app.include_router(_users_router.router)
app.include_router(_oauth_router.router)
app.include_router(_jobs_router.router)
app.include_router(_projects_router.router)
app.include_router(_reporting_router.router)
app.include_router(_sessions_router.router)
app.include_router(_sql_router.router)
app.include_router(_imports_router.router)
app.include_router(_gateway_router.router)
app.include_router(_harness_router.router)
app.include_router(_admin_router.router)
app.include_router(_code_review_router.router)
app.include_router(_search_router.router)
app.include_router(_ws_router.router)


def main() -> None:
    import uvicorn

    uvicorn.run("server.main:app", host=settings.api_host, port=settings.api_port, log_level=settings.log_level.lower())


if __name__ == "__main__":
    main()
