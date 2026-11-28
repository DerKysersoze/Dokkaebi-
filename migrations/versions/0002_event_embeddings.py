"""event embeddings (portable JSON vectors)

Revision ID: 0002_event_embeddings
Revises: 0001_initial
Create Date: 2026-11-20

"""
import sqlalchemy as sa
from alembic import op

revision = "0002_event_embeddings"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("events") as b:
        b.add_column(sa.Column("embedding", sa.JSON(), nullable=True))
        b.add_column(sa.Column("embedded_by", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("events") as b:
        b.drop_column("embedded_by")
        b.drop_column("embedding")
