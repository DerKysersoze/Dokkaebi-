"""Admin user-admin section (docs/mockups/admin-users/README.md):
password_reset_otps table — one-time password-reset codes (raw code shown once
+ stored sha256-only; redeemed on the login screen; atomic one-time claim;
optional kill-live-tokens choice stored per code).

The LIVE schema path is create_all at gateway startup (server/main.py) — this
revision is the record for fresh installs / Postgres parity, same convention as
0008/0009/0010/0011. No existing tables change: view-as reuses the existing
`tokens.subject_type`/`subject_id` columns (new value 'view_as').

Revision ID: 0012_password_reset_otps
Revises: 0011_invite_codes
Create Date: 2026-11-28

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0012_password_reset_otps"
down_revision = "0011_invite_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "password_reset_otps",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("otp_hash", sa.String(length=64), nullable=False),
        sa.Column("kill_live_tokens", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_password_reset_otps_user_id", "password_reset_otps", ["user_id"])
    op.create_index("ix_password_reset_otps_otp_hash", "password_reset_otps", ["otp_hash"])


def downgrade() -> None:
    op.drop_index("ix_password_reset_otps_otp_hash", table_name="password_reset_otps")
    op.drop_index("ix_password_reset_otps_user_id", table_name="password_reset_otps")
    op.drop_table("password_reset_otps")
