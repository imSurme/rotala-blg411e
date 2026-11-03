"""Insert the eight place categories with their default values.

Implements the category table of docs/design/DatabaseSchema.md v1.2 §3.1, which explains each
value (WBS-2.1). A data migration: the values are written here, not imported, so this file never
changes when the models or the collector do. A later change of a default is a new migration.

The downgrade fails while places still use a category; that is intended (unload places first).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    "code",
    "name_en",
    "name_tr",
    "default_visit_minutes",
    "default_fee_try",  # None = unknown, 0 = free
    "default_opening_hours",  # OSM syntax; None = unknown
    "sort_order",
)

ROWS = [
    ("museum", "Museums", "Müzeler", 90, None, "Tu-Su 10:00-17:00", 10),
    ("palace", "Palaces", "Saraylar", 120, None, "Tu-Su 09:00-17:00", 20),
    ("historic", "Historic sites", "Tarihi yerler", 30, None, "Mo-Su 09:00-17:00", 30),
    ("place_of_worship", "Places of worship", "İbadet yerleri", 30, 0, "Mo-Su 09:00-17:00", 40),
    ("viewpoint", "Viewpoints", "Seyir noktaları", 30, 0, "Mo-Su 09:00-22:00", 50),
    ("park", "Parks and gardens", "Parklar ve bahçeler", 60, 0, "Mo-Su 09:00-22:00", 60),
    ("market", "Markets and bazaars", "Çarşılar ve pazarlar", 60, 0, None, 70),
    ("attraction", "Other attractions", "Diğer gezilecek yerler", 60, None, None, 80),
]

categories = sa.table(
    "categories",
    sa.column("code", sa.Text),
    sa.column("name_en", sa.Text),
    sa.column("name_tr", sa.Text),
    sa.column("default_visit_minutes", sa.SmallInteger),
    sa.column("default_fee_try", sa.Numeric(10, 2)),
    sa.column("default_opening_hours", sa.Text),
    sa.column("sort_order", sa.SmallInteger),
)


def upgrade() -> None:
    op.bulk_insert(categories, [dict(zip(COLUMNS, row, strict=True)) for row in ROWS])


def downgrade() -> None:
    op.execute(categories.delete().where(categories.c.code.in_([row[0] for row in ROWS])))
