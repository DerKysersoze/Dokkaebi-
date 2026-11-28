"""SQL browser routes — phpMyAdmin-style, read-only, admin-gated.

The console deliberately sees the WHOLE database across workspaces (that is
the point of the tool), so every route requires the admin tier
(users.is_admin) — the same gate as deployment-level settings, 403 otherwise.
Only SELECTs run: the gate lives in core.sqlbrowser._assert_select_only.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep

router = APIRouter()


def _require_admin(user: AuthUser) -> None:
    if not bool(getattr(user, "is_admin", False)):
        raise HTTPException(403, "admin role required (users.is_admin)")


@router.get("/api/v1/sql/tables")
def list_tables(user: AuthUser = Depends(user_dep)) -> dict:
    """The browser's left rail: every table with its row count + columns."""
    _require_admin(user)
    with SessionLocal() as db:
        return {"tables": service.sql_list_tables(db)}


@router.get("/api/v1/sql/tables/{table}")
def browse_table(
    table: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(user_dep),
) -> dict:
    """One table: column definitions, a page of rows, and the total count."""
    _require_admin(user)
    with SessionLocal() as db:
        return service.sql_browse_table(db, table, limit=limit, offset=offset)


class QueryBody(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)
    limit: int = Field(default=100, ge=1, le=500)


@router.post("/api/v1/sql/query")
def run_query(body: QueryBody, user: AuthUser = Depends(user_dep)) -> dict:
    """Run ONE validated SELECT (read-only console). 400 on anything else."""
    _require_admin(user)
    with SessionLocal() as db:
        return service.sql_run_query(db, body.sql, limit=body.limit)
