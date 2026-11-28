"""jobs.project + mcp_sessions.project — project folders (docs/project-folders.md)

Revision ID: 0006_project_folders
Revises: 0005_code_change_version
Create Date: 2026-11-21

"""
import sqlalchemy as sa
from alembic import op

revision = "0006_project_folders"
down_revision = "0005_code_change_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("project", sa.String(length=120), nullable=True))
    op.create_index("ix_jobs_project", "jobs", ["project"])
    # orphaned-session sorting; linked sessions ignore this (they attach to their job)
    op.add_column("mcp_sessions", sa.Column("project", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("mcp_sessions", "project")
    op.drop_index("ix_jobs_project", table_name="jobs")
    op.drop_column("jobs", "project")
