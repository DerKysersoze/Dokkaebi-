"""Database engine + session factory. Dialect-aware: Postgres in production,
SQLite for local dev/tests (same ORM, same code paths)."""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

_connect_args = {}
if settings.database_url.startswith("sqlite"):
    _connect_args["check_same_thread"] = False

engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def ensure_jobs_surface() -> None:
    """jobs.surface (docs/reporting-area-plan.md §3) — the work-board vs
    reporting-surface flag. create_all only creates MISSING tables — a
    pre-existing `jobs` table needs the idempotent ADD COLUMN (+ index), and
    BOTH entry points can be the one to run it first: the API lifespan
    (server/main.py) and the MCP server (dokkaebi_mcp/instance.py, which
    imports before the API may have restarted). Safe on every call; a no-op
    once applied. Formal record: migration 0015."""
    from sqlalchemy import inspect, text

    if "surface" in {c["name"] for c in inspect(engine).get_columns("jobs")}:
        return
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.execute(text("ALTER TABLE jobs ADD COLUMN surface VARCHAR(16) NOT NULL DEFAULT 'work'"))
        else:
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS surface VARCHAR(16) NOT NULL DEFAULT 'work'"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_jobs_surface ON jobs (surface)"))
