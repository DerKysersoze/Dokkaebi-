"""mcp_sessions — automatic connection records

Revision ID: 0003_mcp_sessions
Revises: 0002_event_embeddings
Create Date: 2026-11-20

"""
import sqlalchemy as sa
from alembic import op

revision = "0003_mcp_sessions"
down_revision = "0002_event_embeddings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("client_name", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("client_version", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("protocol_version", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("transport", sa.String(length=16), nullable=False, server_default="stdio"),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tool_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("first_job_id", sa.String(length=36), nullable=True),
    )
    op.create_index("ix_mcp_sessions_user_id", "mcp_sessions", ["user_id"])
    op.create_index("ix_mcp_sessions_user_started", "mcp_sessions", ["user_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_sessions_user_started", table_name="mcp_sessions")
    op.drop_index("ix_mcp_sessions_user_id", table_name="mcp_sessions")
    op.drop_table("mcp_sessions")
