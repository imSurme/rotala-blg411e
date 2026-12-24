"""Add place_favorites: the places a traveler marked (CR-19, #173).

Additive migration: the previous release keeps working while it runs (CONTRIBUTING §6).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "place_favorites",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("place_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_place_favorites_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["place_id"],
            ["places.id"],
            name=op.f("fk_place_favorites_place_id_places"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "place_id", name=op.f("pk_place_favorites")),
    )
    op.create_index("ix_place_favorites_place", "place_favorites", ["place_id"])


def downgrade() -> None:
    op.drop_table("place_favorites")
