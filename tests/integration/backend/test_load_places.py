"""Integration tests for WBS-1.2 (`load_places_to_db`) against PostgreSQL/PostGIS.

Verifies D-01 acceptance criteria and DatabaseSchema.md §3.1 loader rules:
- Loading `data/processed/cleaned_places.json` succeeds without violating any CHECK, FK,
  UNIQUE (`uq_places_wikidata_active`), or GiST Exclusion (`ex_place_opening_hours_overlap`) rules.
- At least 300 active places are loaded across the 8 categories.
- Re-running the loader with the same input is idempotent and creates no duplicates.
- Places that disappear from the source get `is_active = false` and are never deleted.
- A place an administrator deactivated stays inactive and keeps its mark (#23 PR C, Q-34); it
  deactivates no other place with its Wikidata ID, and a reactivation is not marked (#60 review).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


def test_a_place_needs_a_name_and_keeps_its_first_200_characters(db_session: Session) -> None:
    """BR-09: names of 0, 1, 2, 199, 200 and 201 characters; the longest is cut, not refused."""
    batch = [
        {
            "osm_type": "node",
            "osm_id": 1000 + length,
            "name": "x" * length,
            "category_code": "park",
            "lat": 41.0130,
            "lon": 28.9810,
            "popularity_score": 0.5,
            "hours_status": "default",
            "fee_status": "default",
        }
        for length in (0, 1, 2, 199, 200, 201)
    ]

    stats = load_places_to_db(batch, db_session)

    assert (stats["places_upserted"], stats["places_rejected"]) == (5, 1)
    stored = db_session.execute(text("SELECT osm_id - 1000, length(name) FROM places ORDER BY 1"))
    assert [tuple(row) for row in stored] == [(1, 1), (2, 2), (199, 199), (200, 200), (201, 200)]


def test_load_cleaned_places_artifact_into_postgis(db_session: Session) -> None:
    places_data = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    stats = load_places_to_db(places_data, db_session)

    assert stats["places_upserted"] == len(places_data)
    active_count = db_session.scalar(text("SELECT count(*) FROM places WHERE is_active"))
    assert active_count is not None
    assert active_count >= 300


# --- Administrator deactivations survive a load (#23 PR C; FR-65, FR-06, Q-34) ---------------

MARKED_AT = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)


def small_place(
    osm_id: int, name: str, *, is_active: bool = True, wikidata_id: str | None = None
) -> dict[str, Any]:
    return {
        "osm_type": "node",
        "osm_id": osm_id,
        "name": name,
        "wikidata_id": wikidata_id,
        "category_code": "museum",
        "lat": 41.01,
        "lon": 28.98,
        "is_active": is_active,
    }


def state(db_session: Session, osm_id: int) -> tuple[str, bool, datetime | None]:
    row = db_session.execute(
        text(
            "SELECT name, is_active, deactivated_by_admin_at FROM places"
            " WHERE osm_type = 'node' AND osm_id = :osm_id"
        ),
        {"osm_id": osm_id},
    ).one()
    return row.name, row.is_active, row.deactivated_by_admin_at


def mark_as_deactivated_by_admin(db_session: Session, osm_id: int) -> None:
    db_session.execute(
        text(
            "UPDATE places SET is_active = false, deactivated_by_admin_at = :at"
            " WHERE osm_type = 'node' AND osm_id = :osm_id"
        ),
        {"at": MARKED_AT, "osm_id": osm_id},
    )


def test_a_load_keeps_a_place_an_administrator_deactivated_inactive(db_session: Session) -> None:
    load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)
    mark_as_deactivated_by_admin(db_session, 1)

    # The data still lists the place as active, with a new name.
    stats = load_places_to_db(
        [small_place(1, "Ayasofya-i Kebir"), small_place(2, "Kariye")], db_session
    )

    assert state(db_session, 1) == ("Ayasofya-i Kebir", False, MARKED_AT)
    assert state(db_session, 2) == ("Kariye", True, None)
    assert stats["places_kept_inactive_by_admin"] == 1
    assert stats["places_deactivated"] == 0


def test_a_place_an_administrator_deactivated_stays_marked_when_it_is_missing_and_returns(
    db_session: Session,
) -> None:
    load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)
    mark_as_deactivated_by_admin(db_session, 1)

    missing = load_places_to_db([small_place(2, "Kariye")], db_session)
    assert state(db_session, 1) == ("Ayasofya", False, MARKED_AT)
    assert missing["places_deactivated"] == 0  # it was already inactive

    returned = load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)
    assert state(db_session, 1) == ("Ayasofya", False, MARKED_AT)
    assert returned["places_kept_inactive_by_admin"] == 1


def test_a_place_that_was_only_missing_is_active_again_when_it_returns(
    db_session: Session,
) -> None:
    load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)
    load_places_to_db([small_place(2, "Kariye")], db_session)
    assert state(db_session, 1) == ("Ayasofya", False, None)

    stats = load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)

    assert state(db_session, 1) == ("Ayasofya", True, None)
    assert stats["places_kept_inactive_by_admin"] == 0


def test_a_marked_place_the_data_deactivates_is_not_counted_as_kept(db_session: Session) -> None:
    load_places_to_db([small_place(1, "Ayasofya"), small_place(2, "Kariye")], db_session)
    mark_as_deactivated_by_admin(db_session, 1)

    # The data now deactivates the place itself (e.g. as a duplicate): nothing is held back.
    stats = load_places_to_db(
        [small_place(1, "Ayasofya", is_active=False), small_place(2, "Kariye")], db_session
    )

    assert state(db_session, 1) == ("Ayasofya", False, MARKED_AT)
    assert stats["places_kept_inactive_by_admin"] == 0


# --- A place with the same Wikidata ID that an administrator reactivated (review of #60) ------

QID = "Q47476"


def reactivate(db_session: Session, osm_id: int) -> None:
    """What an administrator's reactivation does (FR-65): active, no mark."""
    db_session.execute(
        text(
            "UPDATE places SET is_active = true, deactivated_by_admin_at = NULL"
            " WHERE osm_type = 'node' AND osm_id = :osm_id"
        ),
        {"osm_id": osm_id},
    )


def load_a_and_its_duplicate_b(db_session: Session) -> None:
    """A is the canonical place, B an inactive duplicate with the same Wikidata ID. Then an
    administrator deactivates A and reactivates B instead, as the 409 message suggests."""
    load_places_to_db(
        [
            small_place(1, "Ayasofya", wikidata_id=QID),
            small_place(2, "Ayasofya Camii", is_active=False, wikidata_id=QID),
        ],
        db_session,
    )
    mark_as_deactivated_by_admin(db_session, 1)
    reactivate(db_session, 2)


@pytest.mark.parametrize("skipped", ["no coverage report", "incomplete category"])
def test_a_place_an_administrator_deactivated_does_not_deactivate_its_qid_twin(
    db_session: Session, tmp_path: Path, skipped: str
) -> None:
    """A stays inactive, so it makes no room under `uq_places_wikidata_active`: B, missing from
    a run that deactivates nothing in its category, stays active (FR-65, FR-06)."""
    load_a_and_its_duplicate_b(db_session)

    options: dict[str, Any] = (
        {"coverage_report_path": tmp_path / "missing_coverage_report.json"}
        if skipped == "no coverage report"
        else {"incomplete_categories": {"museum"}}
    )
    load_places_to_db([small_place(1, "Ayasofya", wikidata_id=QID)], db_session, **options)

    assert state(db_session, 1) == ("Ayasofya", False, MARKED_AT)
    assert state(db_session, 2) == ("Ayasofya Camii", True, None)


def test_a_qid_twin_missing_from_a_complete_run_is_deactivated_and_counted(
    db_session: Session,
) -> None:
    load_a_and_its_duplicate_b(db_session)

    stats = load_places_to_db([small_place(1, "Ayasofya", wikidata_id=QID)], db_session)

    assert state(db_session, 2) == ("Ayasofya Camii", False, None)
    assert stats["places_deactivated"] == 1


def test_a_reactivation_against_the_data_lasts_until_the_next_load(db_session: Session) -> None:
    """Only a deactivation is marked (Q-34): a place the data lists as inactive, here a
    duplicate, is inactive again after the next load (DatabaseSchema §3.1 rule 2)."""
    load_a_and_its_duplicate_b(db_session)

    load_places_to_db(
        [
            small_place(1, "Ayasofya", wikidata_id=QID),
            small_place(2, "Ayasofya Camii", is_active=False, wikidata_id=QID),
        ],
        db_session,
    )

    assert state(db_session, 1) == ("Ayasofya", False, MARKED_AT)
    assert state(db_session, 2) == ("Ayasofya Camii", False, None)
