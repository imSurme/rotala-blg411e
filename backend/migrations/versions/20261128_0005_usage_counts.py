"""Count each traveler's route generations and text edits per Istanbul day.

Implements docs/design/DatabaseSchema.md v1.6 §3.2 (#92; FR-29, agreed on #64): `users.usage_day`
is the Istanbul date the counts `generations` and `text_edits` belong to, null before the first
count. Route generation (WBS-4.4) resets the counts when the day has changed, checks the limit
and adds one in one UPDATE, so two parallel requests cannot both take the last one.

It adds one nullable date, two integers that default to 0 and three CHECKs that every existing
row meets, so the previous release keeps working while this one starts (CONTRIBUTING §6). The
downgrade drops the counts.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    # the full names, as in migration 0002
    "ck_users_generations_not_negative": "generations >= 0",
    "ck_users_text_edits_not_negative": "text_edits >= 0",
    "ck_users_counts_need_day": "usage_day IS NOT NULL OR (generations = 0 AND text_edits = 0)",
}


def upgrade() -> None:
    op.add_column("users", sa.Column("usage_day", sa.Date(), nullable=True))
    op.add_column(
        "users",
        sa.Column("generations", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("text_edits", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(name), "users", condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(name), "users", type_="check")
    op.drop_column("users", "text_edits")
    op.drop_column("users", "generations")
    op.drop_column("users", "usage_day")
