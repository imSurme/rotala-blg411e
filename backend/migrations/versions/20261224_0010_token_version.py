"""Add users.token_version (CR-19: a password change logs out every other device).

Additive migration: every account starts at 0 and tokens without a version count as 0, so nobody is
logged out by the release. The previous release keeps working while it runs (CONTRIBUTING §6).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_users_token_version_not_negative"), "users", "token_version >= 0"
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
