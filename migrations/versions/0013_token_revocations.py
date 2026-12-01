"""Auth redesign (docs/auth-redesign-plan.md §4.4/§5.6):
token_revocations audit table (admin on-behalf token revocation), legacy
tokens backfill from users.key_hash, and users.key_hash made nullable.

The LIVE schema path is create_all at gateway startup (server/main.py) — this
revision is the record for fresh installs / Postgres parity, same convention as
0008/0009/0010/0011/0012. The backfill mirrors the idempotent startup path
server/main.py::_backfill_tokens (pre-`tokens`-table keys keep working after
the users.key_hash auth fallback was removed, core/auth_users.py).

Revision ID: 0013_token_revocations
Revises: 0012_password_reset_otps
Create Date: 2026-11-29

"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0013_token_revocations"
down_revision = "0012_password_reset_otps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "token_revocations",
        sa.Column("id", sa.String(length=36), primary_key=True, default=lambda: str(uuid.uuid4())),
        sa.Column("token_id", sa.String(length=36), nullable=False),
        # No FK on user_id: the audit row must survive user deletion.
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("username_snapshot", sa.String(length=64), nullable=False),
        sa.Column("token_type", sa.String(length=16), nullable=False),
        sa.Column("revoked_by", sa.String(length=36), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("via_view_as", sa.Boolean(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_token_revocations_token_id", "token_revocations", ["token_id"])
    op.create_index("ix_token_revocations_user_id", "token_revocations", ["user_id"])
    op.create_index("ix_token_revocations_revoked_by", "token_revocations", ["revoked_by"])

    bind = op.get_bind()

    # Backfill: every legacy user with a non-empty users.key_hash (pre-`tokens`-
    # table era) gets the matching `tokens` row so their existing key keeps
    # working once the users.key_hash fallback is gone. Idempotent — mirrors
    # server/main.py::_backfill_tokens, which also runs at startup.
    rows = bind.execute(
        sa.text("SELECT id, key_hash FROM users WHERE key_hash IS NOT NULL AND key_hash != ''")
    ).fetchall()
    for user_id, key_hash in rows:
        exists = bind.execute(
            sa.text("SELECT id FROM tokens WHERE user_id = :uid AND key_hash = :kh"),
            {"uid": user_id, "kh": key_hash},
        ).fetchone()
        if exists is None:
            # subject_type 'user' matches the ORM's Python-side default
            # (core/models.py) — the raw INSERT must set it explicitly.
            bind.execute(
                sa.text("INSERT INTO tokens (id, user_id, key_hash, subject_type) VALUES (:tid, :uid, :kh, 'user')"),
                {"tid": str(uuid.uuid4()), "uid": user_id, "kh": key_hash},
            )

    # users.key_hash is no longer written (the auth fallback was removed
    # 2026-11-29) — nullable for row compatibility only.
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("users") as batch_op:
            batch_op.alter_column("key_hash", existing_type=sa.String(length=64), nullable=True)
    else:
        op.alter_column("users", "key_hash", existing_type=sa.String(length=64), nullable=True)


def downgrade() -> None:
    # Note: the backfilled `tokens` rows are NOT removed on downgrade (they are
    # live credentials), and re-tightening users.key_hash would fail if any row
    # is already NULL — so the downgrade only removes the new audit surface.
    op.drop_index("ix_token_revocations_revoked_by", table_name="token_revocations")
    op.drop_index("ix_token_revocations_user_id", table_name="token_revocations")
    op.drop_index("ix_token_revocations_token_id", table_name="token_revocations")
    op.drop_table("token_revocations")
