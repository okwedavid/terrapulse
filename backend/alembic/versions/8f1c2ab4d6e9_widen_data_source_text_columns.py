"""widen data_source text columns

LICENCE and ATTRIBUTION strings were modelled as short VARCHARs. Two registry entries
legitimately exceed those widths, and SQLite silently accepted the overflow while PostgreSQL
raised StringDataRightTruncation during seeding. Widening to TEXT keeps the restriction text
intact rather than truncating it.

Revision ID: 8f1c2ab4d6e9
Revises: 53200dcd3218
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "8f1c2ab4d6e9"
down_revision = "53200dcd3218"
branch_labels = None
depends_on = None

COLUMNS = ["commercial_use", "licence", "spatial_resolution", "temporal_resolution", "docs_url"]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite is dynamically typed; nothing to widen.
        return
    for column in COLUMNS:
        op.alter_column("data_sources", column, type_=sa.Text(), existing_nullable=True)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.alter_column("data_sources", "commercial_use", type_=sa.String(160), existing_nullable=False)
    op.alter_column("data_sources", "licence", type_=sa.String(200), existing_nullable=False)
    op.alter_column("data_sources", "spatial_resolution", type_=sa.String(80), existing_nullable=True)
    op.alter_column("data_sources", "temporal_resolution", type_=sa.String(80), existing_nullable=True)
    op.alter_column("data_sources", "docs_url", type_=sa.String(400), existing_nullable=True)
