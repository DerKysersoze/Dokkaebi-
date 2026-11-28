"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-20

"""
from alembic import op

import core.models  # noqa: F401  (register all models on the metadata)
from core.db import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # v1 keeps one canonical schema across dialects (Postgres / SQLite).
    # Scale-phase migrations (event partitioning, pgvector, read replicas)
    # are added on top when the Postgres deployment grows.
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
