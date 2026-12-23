"""Keep the plan of before the last assistant edit on `routes`, for one undo (CR-16, #229).

One nullable JSON object, empty for every existing route, so the previous release keeps working
(CONTRIBUTING §6). A downgrade drops the kept plans; the routes themselves stay as they are.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("routes", sa.Column("undo_snapshot", JSONB(none_as_null=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_routes_undo_snapshot_object"),
        "routes",
        "jsonb_typeof(undo_snapshot) = 'object'",
    )


def downgrade() -> None:
    op.drop_column("routes", "undo_snapshot")  # PostgreSQL drops its check with it
