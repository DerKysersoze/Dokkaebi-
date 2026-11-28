"""Token subjects + expiry (one-live-token model, Option B agent tokens):
tokens.subject_type / subject_id / expires_at, plus the agent_credentials table
(long-lived agent secrets that mint short-lived agent tokens).

The LIVE schema path is create_all + the idempotent `_migrate_token_subjects()`
at gateway startup (server/main.py) — this revision is the record for fresh
installs / Postgres parity, same convention as 0008/0009.

Revision ID: 0010_token_subjects
Revises: 0009_project_swarm
Create Date: 2026-11-28

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0010_token_subjects"
down_revision = "0009_project_swarm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        existing = {c["name"] for c in sa.inspect(bind).get_columns("tokens")}
        for name, col in (
            ("subject_type", sa.Column("subject_type", sa.String(length=16), server_default="user", nullable=False)),
            ("subject_id", sa.Column("subject_id", sa.String(length=36), nullable=True)),
            ("expires_at", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)),
        ):
            if name in existing:
                continue
            with op.batch_alter_table("tokens") as batch_op:
                batch_op.add_column(col)
        with op.batch_alter_table("tokens") as batch_op:
            batch_op.create_index("ix_tokens_expires_at", ["expires_at"])
    else:
        op.add_column("tokens", sa.Column("subject_type", sa.String(length=16), server_default="user", nullable=False))
        op.add_column("tokens", sa.Column("subject_id", sa.String(length=36), nullable=True))
        op.add_column("tokens", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        op.create_index("ix_tokens_expires_at", "tokens", ["expires_at"])

    op.create_table(
        "agent_credentials",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("agent_id", sa.String(length=36), sa.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_credentials_agent_id", "agent_credentials", ["agent_id"])
    op.create_index("ix_agent_credentials_key_hash", "agent_credentials", ["key_hash"])


def downgrade() -> None:
    op.drop_index("ix_agent_credentials_key_hash", table_name="agent_credentials")
    op.drop_index("ix_agent_credentials_agent_id", table_name="agent_credentials")
    op.drop_table("agent_credentials")
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("tokens") as batch_op:
            batch_op.drop_index("ix_tokens_expires_at")
            batch_op.drop_column("expires_at")
            batch_op.drop_column("subject_id")
            batch_op.drop_column("subject_type")
    else:
        op.drop_index("ix_tokens_expires_at", table_name="tokens")
        op.drop_column("tokens", "expires_at")
        op.drop_column("tokens", "subject_id")
        op.drop_column("tokens", "subject_type")
