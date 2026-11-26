"""Mark the places an administrator deactivated.

Implements docs/design/DatabaseSchema.md v1.4 §3.1 (WBS-2.2, issue #23 PR C; FR-65, Q-34):
`places.deactivated_by_admin_at` is set together with `is_active = false` when an administrator
deactivates a place and cleared when one reactivates it. A data load keeps a marked place
inactive and never writes the mark, so an administrator's deactivation wins over the data.

The downgrade drops the marks; the places stay inactive, so nothing is reactivated by it.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "places", sa.Column("deactivated_by_admin_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_places_admin_deactivated_inactive"),  # the full name, as in migration 0002
        "places",
        "deactivated_by_admin_at IS NULL OR NOT is_active",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_places_admin_deactivated_inactive"), "places", type_="check")
    op.drop_column("places", "deactivated_by_admin_at")
