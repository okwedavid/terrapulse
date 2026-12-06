"""add reviewer provenance and the super_admin role

Reports could already be verified, but the record did not say *how* the moderator checked, so a
verdict was unauditable. This adds verification_method and the super_admin role tier.

Revision ID: 9c2e5b7d4a10
Revises: 8f1c2ab4d6e9
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "9c2e5b7d4a10"
down_revision = "8f1c2ab4d6e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("community_reports", sa.Column("verification_method", sa.String(32), nullable=True))
    op.add_column("report_reviews", sa.Column("detail", sa.JSON(), nullable=True))
    op.execute(
        "INSERT INTO roles (name, description) VALUES "
        "('super_admin', 'Super administrator: grants and revokes admin, moderates reports') "
        "ON CONFLICT (name) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM roles WHERE name = 'super_admin'")
    op.drop_column("report_reviews", "detail")
    op.drop_column("community_reports", "verification_method")
