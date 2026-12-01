"""Skill-rule revisions (docs/skill-serving-plan.md): append-only history of the
server-served rules MD. Latest row (max version) = the current rules served to
every MCP client (get_skill_md tool / dokkaebi://skill.md resource); the repo
file docs/skill/dokkaebi-skill.md is the seed + reset source only.

The LIVE schema path is create_all at gateway startup (server/main.py) — this
revision is the record for fresh installs / Postgres parity, same convention
as 0008–0013.

Revision ID: 0014_skill_rule_revisions
Revises: 0013_token_revocations
Create Date: 2026-11-30

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0014_skill_rule_revisions"
down_revision = "0013_token_revocations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_rule_revisions",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column("version_label", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("action", sa.String(length=16), nullable=False),  # created | updated | reset
        # Username snapshot (like token_revocations.revoked_by) — the audit row
        # must survive user deletion.
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_skill_rule_revisions_version", "skill_rule_revisions", ["version"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_skill_rule_revisions_version", table_name="skill_rule_revisions")
    op.drop_table("skill_rule_revisions")
