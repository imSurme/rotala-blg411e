"""Store the versioned admission pricing snapshot on routes (#176).

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("routes", sa.Column("admission_pricing", JSONB(none_as_null=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_routes_admission_pricing_object"),
        "routes",
        "jsonb_typeof(admission_pricing) = 'object'",
    )


def downgrade() -> None:
    # Prevent a writer from inserting a snapshot between checking and dropping the column.
    op.execute("LOCK TABLE routes IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM routes WHERE admission_pricing IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade with populated admission pricing snapshots';
            END IF;
        END;
        $$;
        """)
    op.drop_column("routes", "admission_pricing")
