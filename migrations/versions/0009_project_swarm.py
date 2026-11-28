"""Project-Swarm (docs/project-swarm.md): projects + project_members +
project_summaries — the metadata layer above the free-text `jobs.project`
folder string: human-set goals (endstates), work-type filters, sharing pips,
and the archived multi-level reports. Seeds one projects row per existing
folder, owned by the folder's user.

Revision ID: 0009_project_swarm
Revises: 0008_mcp_session_events
Create Date: 2026-11-24

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0009_project_swarm"
down_revision = "0008_mcp_session_events"
branch_labels = None
depends_on = None


def _unique(constraint: str, table: str, cols: list[str]) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(table) as batch_op:
            batch_op.create_unique_constraint(constraint, cols)
    else:
        op.create_unique_constraint(constraint, table, cols)


def _drop_unique(constraint: str, table: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_constraint(constraint, type_="unique")
    else:
        op.drop_constraint(constraint, table, type_="unique")


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("goal", sa.Text(), nullable=True),
        sa.Column("goal_set_by", sa.String(length=64), nullable=True),
        sa.Column("goal_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("goal_history", sa.JSON(), nullable=False),
        sa.Column("work_type_allow", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])
    _unique("uq_project_owner_name", "projects", ["owner_id", "name"])

    op.create_table(
        "project_members",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False, server_default="member"),
        sa.Column("granted_by", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"])
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])
    _unique("uq_project_member", "project_members", ["project_id", "user_id"])

    op.create_table(
        "project_summaries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("window", sa.String(length=8), nullable=False, server_default="1w"),
        sa.Column("markdown", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("job_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("event_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_project_summaries_project_id", "project_summaries", ["project_id"])
    op.create_index("ix_project_summaries_proj_created", "project_summaries", ["project_id", "created_at"])

    # Seed: one projects row per existing folder, owned by the folder's user
    # (the string stays the assignment key; this is metadata on top of it).
    bind = op.get_bind()
    for user_id, name in bind.execute(
        sa.text(
            "SELECT DISTINCT user_id, project FROM jobs "
            "WHERE project IS NOT NULL AND project <> '' AND project <> 'Unsorted'"
        )
    ).all():
        bind.execute(
            sa.text(
                "INSERT INTO projects (id, owner_id, name, created_by) "
                "VALUES (:id, :owner_id, :name, 'imported')"
            ),
            {"id": str(uuid.uuid4()), "owner_id": user_id, "name": name},
        )


def downgrade() -> None:
    op.drop_index("ix_project_summaries_proj_created", table_name="project_summaries")
    op.drop_index("ix_project_summaries_project_id", table_name="project_summaries")
    op.drop_table("project_summaries")
    _drop_unique("uq_project_member", "project_members")
    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_index("ix_project_members_project_id", table_name="project_members")
    op.drop_table("project_members")
    _drop_unique("uq_project_owner_name", "projects")
    op.drop_index("ix_projects_owner_id", table_name="projects")
    op.drop_table("projects")
