"""Add users.preferences: the usual choices for a new trip (CR-19).

Additive migration: null means nothing was saved. The previous release keeps working while it runs
(CONTRIBUTING §6).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("preferences", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_users_preferences_object"), "users", "jsonb_typeof(preferences) = 'object'"
    )


def downgrade() -> None:
    op.drop_column("users", "preferences")
