"""code_changes.version — deterministic per-job sequence for "latest"

Revision ID: 0005_code_change_version
Revises: 0004_work_types
Create Date: 2026-11-20

`created_at` is second-resolution (SQLite), so two proposals in the same
second tied on `created_at` and "latest" was decided by UUID tie-break —
approving v2 could still show v1's review state. `version` fixes the order.
SQLite: constraints need batch mode; the add/backfill are guarded so a
partially-applied run can be re-executed cleanly.
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_code_change_version"
down_revision = "0004_work_types"
branch_labels = None
depends_on = None

BACKFILL = sa.text(
    """
    UPDATE code_changes SET version = (
        SELECT count(*) FROM code_changes c2
        WHERE c2.job_id = code_changes.job_id
          AND (c2.created_at < code_changes.created_at
               OR (c2.created_at = code_changes.created_at AND c2.id < code_changes.id))
    ) + 1
    """
)


def _has_version_column() -> bool:
    return any(c["name"] == "version" for c in sa.inspect(op.get_bind()).get_columns("code_changes"))


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_version_column():
        op.add_column("code_changes", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.execute(BACKFILL)
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("code_changes") as batch_op:
            batch_op.create_unique_constraint("uq_code_change_job_version", ["job_id", "version"])
    else:
        op.create_unique_constraint("uq_code_change_job_version", "code_changes", ["job_id", "version"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("code_changes") as batch_op:
            batch_op.drop_constraint("uq_code_change_job_version", type_="unique")
            batch_op.drop_column("version")
    else:
        op.drop_constraint("uq_code_change_job_version", "code_changes", type_="unique")
        op.drop_column("code_changes", "version")
