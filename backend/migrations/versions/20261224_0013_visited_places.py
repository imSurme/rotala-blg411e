"""Add visited_places: the visits a traveler marked as visited (CR-21, #299).

Additive migration: the previous release keeps working while it runs (CONTRIBUTING §6).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "visited_places",
        sa.Column("route_id", sa.Uuid(), nullable=False),
        sa.Column("place_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["route_id"],
            ["routes.id"],
            name=op.f("fk_visited_places_route_id_routes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["place_id"],
            ["places.id"],
            name=op.f("fk_visited_places_place_id_places"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("route_id", "place_id", name=op.f("pk_visited_places")),
    )
    op.create_index("ix_visited_places_place", "visited_places", ["place_id"])


def downgrade() -> None:
    op.drop_table("visited_places")
