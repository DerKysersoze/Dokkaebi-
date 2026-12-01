"""Reporting surface (docs/reporting-area-plan.md): the `report_feed` store
(append-only AI-summary request feed) + `jobs.surface` (the work-board vs
reporting-surface flag — "reporting" jobs are hidden from board/rail/search
but stay auditable).

The LIVE schema path is create_all at gateway startup (server/main.py) — this
revision is the record for fresh installs / Postgres parity, same convention
as 0008–0014.

Revision ID: 0015_report_feed
Revises: 0014_skill_rule_revisions
Create Date: 2026-12-01

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0015_report_feed"
down_revision = "0014_skill_rule_revisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # jobs.surface — server-assigned; existing rows are all "work".
    op.add_column(
        "jobs",
        sa.Column(
            "surface",
            sa.String(length=16),
            nullable=False,
            server_default="work",
        ),
    )
    op.create_index("ix_jobs_surface", "jobs", ["surface"])

    op.create_table(
        "report_feed",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        # Timeframe (decision 6): USER-SELECTED — the bounds are the source of
        # truth; window is stored as "custom" (the project_summaries convention).
        sa.Column("window", sa.String(length=8), nullable=False, server_default="custom"),
        sa.Column("range_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("range_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),  # the INPUT level — v1: "ludicrous"
        sa.Column("state", sa.String(length=16), nullable=False, server_default="requested"),
        sa.Column("requester", sa.String(length=64), nullable=False),
        sa.Column(
            "source_report_id",
            sa.String(length=36),
            sa.ForeignKey("project_summaries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("agent_id", sa.String(length=36), sa.ForeignKey("agents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("producing_job_id", sa.String(length=36), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("headline", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("tokens_in", sa.BigInteger(), nullable=True),
        sa.Column("tokens_out", sa.BigInteger(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(12, 4), nullable=True),
        sa.Column("template", sa.String(length=32), nullable=True),  # RESERVED for the custom-MD phase
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("fed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_report_feed_project_id", "report_feed", ["project_id"])
    op.create_index("ix_report_feed_state", "report_feed", ["state"])
    op.create_index("ix_report_feed_agent_id", "report_feed", ["agent_id"])
    op.create_index("ix_report_feed_producing_job_id", "report_feed", ["producing_job_id"])
    op.create_index("ix_report_feed_proj_created", "report_feed", ["project_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_report_feed_proj_created", table_name="report_feed")
    op.drop_index("ix_report_feed_producing_job_id", table_name="report_feed")
    op.drop_index("ix_report_feed_agent_id", table_name="report_feed")
    op.drop_index("ix_report_feed_state", table_name="report_feed")
    op.drop_index("ix_report_feed_project_id", table_name="report_feed")
    op.drop_table("report_feed")
    op.drop_index("ix_jobs_surface", table_name="jobs")
    op.drop_column("jobs", "surface")
