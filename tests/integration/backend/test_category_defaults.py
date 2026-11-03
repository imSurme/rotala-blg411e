"""Migration 0003: the eight categories and their default values (DatabaseSchema.md §3.1).

The expected rows are the values of §3.1. Changing a default later means a new data migration and
an update of this table, never an edit of 0003.
"""

from decimal import Decimal
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from data.scripts.collect_places import CATEGORIES

pytestmark = pytest.mark.integration

FREE = Decimal("0.00")
UNKNOWN = None  # fee or hours: the place is "unknown" and the UI warns

# code, name_en, name_tr, visit minutes, fee in lira, opening hours (OSM syntax), sort order
EXPECTED = [
    ("museum", "Museums", "Müzeler", 90, UNKNOWN, "Tu-Su 10:00-17:00", 10),
    ("palace", "Palaces", "Saraylar", 120, UNKNOWN, "Tu-Su 09:00-17:00", 20),
    ("historic", "Historic sites", "Tarihi yerler", 30, UNKNOWN, "Mo-Su 09:00-17:00", 30),
    ("place_of_worship", "Places of worship", "İbadet yerleri", 30, FREE, "Mo-Su 09:00-17:00", 40),
    ("viewpoint", "Viewpoints", "Seyir noktaları", 30, FREE, "Mo-Su 09:00-22:00", 50),
    ("park", "Parks and gardens", "Parklar ve bahçeler", 60, FREE, "Mo-Su 09:00-22:00", 60),
    ("market", "Markets and bazaars", "Çarşılar ve pazarlar", 60, FREE, UNKNOWN, 70),
    ("attraction", "Other attractions", "Diğer gezilecek yerler", 60, UNKNOWN, UNKNOWN, 80),
]


def rows(engine: Engine, sql: str) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql))]


def test_the_eight_categories_have_the_documented_defaults(engine: Engine) -> None:
    assert (
        rows(
            engine,
            "SELECT code, name_en, name_tr, default_visit_minutes, default_fee_try,"
            " default_opening_hours, sort_order FROM categories ORDER BY sort_order",
        )
        == EXPECTED
    )


def test_codes_match_the_data_pipeline(engine: Engine) -> None:
    # Deniz's collector assigns these codes; a place with any other code would fail its foreign key.
    assert {code for (code,) in rows(engine, "SELECT code FROM categories")} == set(CATEGORIES)


def test_downgrade_removes_the_rows_and_upgrade_restores_them(
    engine: Engine, alembic_cfg: Config
) -> None:
    command.downgrade(alembic_cfg, "0002")
    try:
        assert rows(engine, "SELECT count(*) FROM categories") == [(0,)]
    finally:
        command.upgrade(alembic_cfg, "head")
    assert len(rows(engine, "SELECT code FROM categories")) == len(EXPECTED)
