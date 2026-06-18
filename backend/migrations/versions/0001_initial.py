"""initial schema: pgvector extension + all tables

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-18

This initial migration enables the pgvector extension and then creates every table defined on
``Base.metadata``. Because the schema has a circular FK dependency between ``requirement`` and
``requirement_version`` (``requirement.current_version_id`` <-> ``requirement_version.requirement_id``),
the tables are created directly from the metadata, which emits the ``current_version_id`` foreign key
via ALTER after both tables exist (the column is declared with ``use_alter=True``). Downgrade drops
everything.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.db.base import Base

# Importing app.models registers every table on Base.metadata.
import app.models  # noqa: F401

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # pgvector must exist before any VECTOR column is created.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    bind = op.get_bind()
    # create_all honors table dependency ordering and emits the use_alter FK
    # (requirement.current_version_id -> requirement_version.id) after both tables exist.
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
    # Leave the vector extension in place on downgrade (other schemas may depend on it).
