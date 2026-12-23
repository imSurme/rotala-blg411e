"""Add place_reviews table (WBS-12.1, FR-67, FR-68, #173).

Additive migration: introduces `place_reviews` referencing `places` and `users` with
ON DELETE CASCADE so account deletion removes reviews cleanly (FR-17). The previous release keeps
working while this migration runs (CONTRIBUTING §6).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "place_reviews",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("place_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_place_reviews"),
        sa.ForeignKeyConstraint(
            ["place_id"],
            ["places.id"],
            name="fk_place_reviews_place_id_places",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_place_reviews_user_id_users",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name=op.f("ck_place_reviews_rating_range")),
        sa.CheckConstraint(
            "comment IS NULL OR char_length(comment) <= 1000",
            name=op.f("ck_place_reviews_comment_length"),
        ),
        sa.UniqueConstraint("place_id", "user_id", name="uq_place_reviews_place_user"),
    )
    op.create_index("ix_place_reviews_place", "place_reviews", ["place_id"])
    op.create_index("ix_place_reviews_user", "place_reviews", ["user_id"])
    op.execute(
        "CREATE TRIGGER trg_place_reviews_updated_at BEFORE UPDATE ON place_reviews"
        " FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_place_reviews_updated_at ON place_reviews")
    op.drop_index("ix_place_reviews_user", table_name="place_reviews")
    op.drop_index("ix_place_reviews_place", table_name="place_reviews")
    op.drop_table("place_reviews")
