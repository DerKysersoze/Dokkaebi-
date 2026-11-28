"""mcp_session_events — per-connection call log (P1)

Revision ID: 0008_mcp_session_events
Revises: 0007_admin_settings
Create Date: 2026-11-22

"""
import sqlalchemy as sa
from alembic import op

revision = "0008_mcp_session_events"
down_revision = "0007_admin_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_session_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("mcp_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(length=64), nullable=False),
        sa.Column("tool_name", sa.String(length=128), nullable=True),
        sa.Column("args_digest", sa.Text(), nullable=True),
        sa.Column("is_error", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mcp_session_events_session_id", "mcp_session_events", ["session_id"])
    op.create_index("ix_mcp_sev_sid_id", "mcp_session_events", ["session_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_mcp_sev_sid_id", table_name="mcp_session_events")
    op.drop_index("ix_mcp_session_events_session_id", table_name="mcp_session_events")
    op.drop_table("mcp_session_events")
