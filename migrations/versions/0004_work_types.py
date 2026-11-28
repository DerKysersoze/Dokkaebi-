"""jobs.work_type + jobs.fingerprint — workflow-aware card

Revision ID: 0004_work_types
Revises: 0003_mcp_sessions
Create Date: 2026-11-20

"""
import sqlalchemy as sa
from alembic import op

revision = "0004_work_types"
down_revision = "0003_mcp_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("work_type", sa.String(length=32), nullable=True))
    op.add_column("jobs", sa.Column("fingerprint", sa.JSON(), nullable=True))
    op.create_index("ix_jobs_work_type", "jobs", ["work_type"])


def downgrade() -> None:
    op.drop_index("ix_jobs_work_type", table_name="jobs")
    op.drop_column("jobs", "fingerprint")
    op.drop_column("jobs", "work_type")
