"""Admin console (docs/mockups/admin-area/README.md):
users.is_admin + tokens.last_used_at + mcp_sessions.hidden + two-tier settings table.

Revision ID: 0007_admin_settings
Revises: 0006_project_folders
Create Date: 2026-11-21

"""
import sqlalchemy as sa
from alembic import op

revision = "0007_admin_settings"
down_revision = "0006_project_folders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # One flag, not RBAC — v1 promotion is the seed script (`--admin`) or an admin's PATCH (P2).
    op.add_column("users", sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()))

    # PAT hygiene + self-lockout guard (409 on revoking the last credential).
    op.add_column("tokens", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))

    # "Hide" action: view-level suppression in console/board strip — never a delete.
    op.add_column(
        "mcp_sessions", sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false())
    )

    # Two tiers, one table: user_id NULL = deployment (admin-managed), else per-user.
    op.create_table(
        "settings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("updated_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # (key, user_id) keeps one row per setting per workspace …
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("settings") as batch_op:
            batch_op.create_unique_constraint("uq_setting_key_user", ["key", "user_id"])
    else:
        op.create_unique_constraint("uq_setting_key_user", "settings", ["key", "user_id"])
    # … and a filtered unique index for the deployment tier: NULLs are distinct in
    # composite uniques on BOTH SQLite and Postgres, so `user_id IS NULL` rows need
    # their own uniqueness guard (one deployment row per key).
    op.execute("CREATE UNIQUE INDEX uq_setting_deployment_key ON settings (key) WHERE user_id IS NULL")


def downgrade() -> None:
    op.execute("DROP INDEX uq_setting_deployment_key")
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("settings") as batch_op:
            batch_op.drop_constraint("uq_setting_key_user", type_="unique")
    else:
        op.drop_constraint("uq_setting_key_user", "settings", type_="unique")
    op.drop_table("settings")
    op.drop_column("mcp_sessions", "hidden")
    op.drop_column("tokens", "last_used_at")
    op.drop_column("users", "is_admin")
