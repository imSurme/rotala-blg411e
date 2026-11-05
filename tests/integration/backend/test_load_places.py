"""Integration tests for WBS-1.2 (`load_places_to_db`) against PostgreSQL/PostGIS.

Verifies D-01 acceptance criteria and DatabaseSchema.md §3.1 loader rules:
- Loading `data/processed/cleaned_places.json` succeeds without violating any CHECK, FK,
  UNIQUE (`uq_places_wikidata_active`), or GiST Exclusion (`ex_place_opening_hours_overlap`) rules.
- At least 300 active places are loaded across the 8 categories.
- Re-running the loader with the same input is idempotent and creates no duplicates.
- Places that disappear from the source get `is_active = false` and are never deleted.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from data.scripts.load_places import load_places_to_db

pytestmark = pytest.mark.integration

CLEANED_PLACES_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "processed" / "cleaned_places.json"
)


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """Provide a Session bound to a rollback-only outer transaction via savepoints."""
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()


def test_load_places_idempotent_upsert_and_deactivation(db_session: Session) -> None:
    batch = [
        {
            "osm_type": "way",
            "osm_id": 335415778,
            "wikidata_id": "Q170495",
            "name": "Topkapı Sarayı",
            "name_en": "Topkapi Palace",
            "description": "Ottoman imperial palace",
            "category_code": "palace",
            "extra_categories": ["museum", "historic"],
            "lat": 41.0115,
            "lon": 28.9833,
            "address": "Cankurtaran, Fatih",
            "website": "https://www.millisaraylar.gov.tr",
            "wikidata_sitelinks": 95,
            "popularity_score": 0.96,
            "visit_minutes": 180,
            "opening_hours_raw": "Mo, We-Su 09:00-18:00",
            "hours_status": "osm",
            "fee_status": "unknown",
            "is_active": True,
            "opening_hours_intervals": [
                {"weekday": d, "opens_minute": 540, "closes_minute": 1080}
                for d in (0, 2, 3, 4, 5, 6)
            ],
            "fees": [],
        },
        {
            "osm_type": "node",
            "osm_id": 10284696709,
            "wikidata_id": "Q170495",
            "name": "Topkapı Sarayı",
            "category_code": "museum",
            "extra_categories": [],
            "lat": 41.0116,
            "lon": 28.9834,
            "popularity_score": 0.80,
            "hours_status": "default",
            "fee_status": "unknown",
            "is_active": False,
            "opening_hours_intervals": [],
            "fees": [],
        },
        {
            "osm_type": "way",
            "osm_id": 44444,
            "wikidata_id": None,
            "name": "Gülhane Parkı",
            "category_code": "park",
            "extra_categories": [],
            "lat": 41.0130,
            "lon": 28.9810,
            "popularity_score": 0.70,
            "hours_status": "default",
            "fee_status": "default",
            "is_active": True,
            "opening_hours_intervals": [
                {"weekday": d, "opens_minute": 540, "closes_minute": 1320} for d in range(7)
            ],
            "fees": [],
        },
    ]

    stats1 = load_places_to_db(batch, db_session)
    assert stats1["places_upserted"] == 3

    # Re-running the loader with the same input creates no duplicates (D-01)
    stats2 = load_places_to_db(batch, db_session)
    assert stats2["places_upserted"] == 3
    total_count = db_session.scalar(text("SELECT count(*) FROM places"))
    active_count = db_session.scalar(text("SELECT count(*) FROM places WHERE is_active"))
    assert total_count == 3
    assert active_count == 2

    # When a place disappears from the source, it gets is_active = false (Loader Rule 2)
    stats3 = load_places_to_db(batch[:2], db_session, deactivate_missing=True)
    assert stats3["places_deactivated"] == 1
    gulhane_active = db_session.scalar(
        text("SELECT is_active FROM places WHERE osm_type = 'way' AND osm_id = 44444")
    )
    assert gulhane_active is False


def test_load_cleaned_places_artifact_into_postgis(db_session: Session) -> None:
    places_data = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    stats = load_places_to_db(places_data, db_session)

    assert stats["places_upserted"] == len(places_data)
    active_count = db_session.scalar(text("SELECT count(*) FROM places WHERE is_active"))
    assert active_count is not None
    assert active_count >= 300
