"""Add explanation_translations and count the translations of a day (CR-26; FR-24, FR-28, FR-29).

`explanation_translations` keeps a route's explanations in the other language, by the original
text. `users.translations` counts a traveler's translations of the day `usage_day`, like
`generations` and `text_edits`, and `llm_calls.purpose` gets the value `translate`.

Additive migration: the previous release keeps working while it runs (CONTRIBUTING §6). The
downgrade deletes the translations and the `translate` rows of the call log, which the older rule
does not allow.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURPOSE = "ck_llm_calls_purpose"
USER_CHECKS = {
    "ck_users_translations_not_negative": "translations >= 0",
    "ck_users_translations_need_day": "usage_day IS NOT NULL OR translations = 0",
}


def upgrade() -> None:
    op.create_table(
        "explanation_translations",
        sa.Column("route_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("source_hash", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "language IN ('en', 'tr')", name=op.f("ck_explanation_translations_language")
        ),
        sa.CheckConstraint(
            "char_length(source_hash) = 64",
            name=op.f("ck_explanation_translations_source_hash_length"),
        ),
        sa.CheckConstraint(
            "char_length(text) BETWEEN 1 AND 1000",
            name=op.f("ck_explanation_translations_text_length"),
        ),
        sa.ForeignKeyConstraint(
            ["route_id"],
            ["routes.id"],
            name=op.f("fk_explanation_translations_route_id_routes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "route_id", "language", "source_hash", name=op.f("pk_explanation_translations")
        ),
    )
    op.add_column(
        "users",
        sa.Column("translations", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    for name, condition in USER_CHECKS.items():
        op.create_check_constraint(op.f(name), "users", condition)
    op.drop_constraint(op.f(PURPOSE), "llm_calls", type_="check")
    op.create_check_constraint(
        op.f(PURPOSE), "llm_calls", "purpose IN ('generate', 'repair', 'edit_parse', 'translate')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM llm_calls WHERE purpose = 'translate'")
    op.drop_constraint(op.f(PURPOSE), "llm_calls", type_="check")
    op.create_check_constraint(
        op.f(PURPOSE), "llm_calls", "purpose IN ('generate', 'repair', 'edit_parse')"
    )
    for name in USER_CHECKS:
        op.drop_constraint(op.f(name), "users", type_="check")
    op.drop_column("users", "translations")
    op.drop_table("explanation_translations")
