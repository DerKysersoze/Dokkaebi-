"""Invite-code auth (docs/mockups/invite-codes/README.md):
invite_codes table (one-time registration codes, raw code shown once + stored
sha256-only) and users.password_hash / users.must_change_password (scrypt KDF
string; flag on the bootstrapped admin/admin account until first change).

The LIVE schema path is create_all + the idempotent `_migrate_invite_auth()`
at gateway startup (server/main.py) — this revision is the record for fresh
installs / Postgres parity, same convention as 0008/0009/0010.

Revision ID: 0011_invite_codes
Revises: 0010_token_subjects
Create Date: 2026-11-28

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0011_invite_codes"
down_revision = "0010_token_subjects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        existing = {c["name"] for c in sa.inspect(bind).get_columns("users")}
        if "password_hash" not in existing:
            with op.batch_alter_table("users") as batch_op:
                batch_op.add_column(sa.Column("password_hash", sa.String(length=255), nullable=True))
        if "must_change_password" not in existing:
            with op.batch_alter_table("users") as batch_op:
                batch_op.add_column(
                    sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false())
                )
    else:
        op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))
        op.add_column(
            "users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "invite_codes",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_invite_codes_code_hash", "invite_codes", ["code_hash"])
    op.create_index("ix_invite_codes_created_by", "invite_codes", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_invite_codes_created_by", table_name="invite_codes")
    op.drop_index("ix_invite_codes_code_hash", table_name="invite_codes")
    op.drop_table("invite_codes")
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("must_change_password")
            batch_op.drop_column("password_hash")
    else:
        op.drop_column("users", "must_change_password")
        op.drop_column("users", "password_hash")
