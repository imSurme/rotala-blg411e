"""Allow accommodation stops (midday breaks and end-of-day returns) in `route_stops`.

Implements CR-16: extends `route_stops.kind` from `('visit', 'meal')` to
`('visit', 'meal', 'accommodation')`. Existing `ck_route_stops_visit_has_place` already ensures
`place_id IS NULL` for non-visit stops. Backward-compatible with the previous release
(CONTRIBUTING §6).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_route_stops_kind"


def upgrade() -> None:
    op.drop_constraint(op.f(CONSTRAINT), "route_stops", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT), "route_stops", "kind IN ('visit', 'meal', 'accommodation')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM route_stops WHERE kind = 'accommodation'")
    op.drop_constraint(op.f(CONSTRAINT), "route_stops", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "route_stops", "kind IN ('visit', 'meal')")
