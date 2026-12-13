"""Acceptance tests: the @SC-06 scenarios of tests/acceptance/features/place_data.feature."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from data.scripts.collect_places import CATEGORIES
from data.scripts.load_places import format_load_report, load_places_to_db

pytestmark = pytest.mark.integration

CLEANED_PLACES_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "processed" / "cleaned_places.json"
)


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """Provide a rollback-only Session and dispose pooled PostGIS connections afterwards."""
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()
    engine.dispose()


def test_SC06_top_100_places_and_active_museums_have_checked_data_with_sources(
    db_session: Session,
) -> None:
    """Implements @SC-06 (@US-01, @US-02, @US-03, @FR-01, @FR-02, @FR-03, @FR-05)."""
    places_data = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    load_places_to_db(places_data, db_session, deactivate_missing=False)

    # @FR-01, @FR-02: >= 300 active places across all 8 categories
    active_count = db_session.scalar(text("SELECT count(*) FROM places WHERE is_active"))
    assert active_count is not None
    assert active_count >= 300
    active_cats = set(
        db_session.scalars(text("SELECT DISTINCT category_code FROM places WHERE is_active")).all()
    )
    assert active_cats == set(CATEGORIES)

    # @FR-03 (CR-02, #130; CR-04, #138): Top 100 places (including the entire rank-100 tie
    # group) have verified hours with source URL & check date wherever an official page
    # publishes them, and osm/default/unknown without a source URL otherwise; fees are verified
    # (with source+date), synthetic (museums only, no source), osm (no synthetic rows) or
    # unknown/default (no fee rows); places of worship, markets and parks keep their free
    # category default (CR-04).
    top100 = db_session.execute(
        text(
            """
            WITH cutoff AS (
              SELECT popularity_score AS min_pop
              FROM places
              WHERE is_active
              ORDER BY popularity_score DESC
              OFFSET 99 LIMIT 1
            )
            SELECT id, name, hours_status, hours_source_url, hours_checked_at, fee_status
            FROM places, cutoff
            WHERE is_active AND popularity_score >= cutoff.min_pop
            ORDER BY popularity_score DESC, osm_type, osm_id
            """
        )
    ).all()
    assert len(top100) >= 100

    for row in top100:
        assert row.hours_status in ("verified", "osm", "default", "unknown"), (
            f"{row.name} hours_status={row.hours_status}"
        )
        if row.hours_status == "verified":
            assert row.hours_source_url is not None
            assert row.hours_source_url.startswith(("http://", "https://"))
            assert row.hours_checked_at is not None
            hours_count = db_session.scalar(
                text("SELECT count(*) FROM place_opening_hours WHERE place_id = :pid"),
                {"pid": row.id},
            )
            assert hours_count is not None
            assert hours_count > 0
        else:
            assert row.hours_source_url is None
            assert row.hours_checked_at is None

        assert row.fee_status in ("verified", "osm", "default", "synthetic", "unknown")
        fee_rows = db_session.execute(
            text(
                "SELECT visitor_type, amount, is_synthetic, source_url, checked_at"
                " FROM place_fees WHERE place_id = :pid"
            ),
            {"pid": row.id},
        ).all()
        if row.fee_status == "verified":
            assert len(fee_rows) > 0
            for f in fee_rows:
                assert f.is_synthetic is False
                assert f.source_url is not None
                assert f.checked_at is not None
        elif row.fee_status == "osm":
            for f in fee_rows:
                assert f.is_synthetic is False
        elif row.fee_status == "synthetic":
            assert any(f.is_synthetic for f in fee_rows)
            for f in fee_rows:
                if f.is_synthetic:
                    assert f.amount > 0
                    assert f.source_url is None
                    assert f.checked_at is None
        else:
            assert len(fee_rows) == 0

    # Global provenance check: every verified place in the DB has source URL, check date, and rows
    bad_verified_hours = db_session.execute(
        text(
            """
            SELECT p.id, p.name
            FROM places p
            WHERE p.is_active
              AND p.hours_status = 'verified'
              AND (
                p.hours_source_url IS NULL
                OR p.hours_checked_at IS NULL
                OR NOT EXISTS (
                  SELECT 1 FROM place_opening_hours h WHERE h.place_id = p.id
                )
              )
            """
        )
    ).all()
    assert bad_verified_hours == []
    verified_hours_total = db_session.scalar(
        text("SELECT count(*) FROM places WHERE is_active AND hours_status = 'verified'")
    )
    assert verified_hours_total is not None
    assert verified_hours_total >= 35

    # @FR-05: Every active place whose main or extra category is museum has both
    # foreign and citizen fees, with every synthetic fee flagged and without a source URL.
    missing_museum_fees = db_session.execute(
        text(
            """
            SELECT p.id, p.name, p.fee_status
            FROM places p
            WHERE p.is_active
              AND (
                p.category_code = 'museum'
                OR EXISTS (
                  SELECT 1 FROM place_extra_categories e
                  WHERE e.place_id = p.id AND e.category_code = 'museum'
                )
              )
              AND (
                NOT EXISTS (
                  SELECT 1 FROM place_fees f
                  WHERE f.place_id = p.id AND f.visitor_type = 'foreign'
                )
                OR NOT EXISTS (
                  SELECT 1 FROM place_fees f
                  WHERE f.place_id = p.id AND f.visitor_type = 'citizen'
                )
              )
            """
        )
    ).all()
    assert missing_museum_fees == []

    bad_synthetic_fees = db_session.execute(
        text(
            """
            SELECT f.place_id, f.visitor_type
            FROM place_fees f
            JOIN places p ON p.id = f.place_id
            WHERE f.is_synthetic
              AND (
                f.source_url IS NOT NULL
                OR f.checked_at IS NOT NULL
                OR f.amount <= 0
                OR p.fee_status <> 'synthetic'
                OR (
                  p.category_code <> 'museum'
                  AND NOT EXISTS (
                    SELECT 1 FROM place_extra_categories e
                    WHERE e.place_id = p.id AND e.category_code = 'museum'
                  )
                )
              )
            """
        )
    ).all()
    assert bad_synthetic_fees == []


def test_SC06_loading_same_data_twice_creates_no_duplicates(db_session: Session) -> None:
    """Implements @SC-06 @US-02 @FR-06: Loading the same data twice creates no duplicates."""
    sample = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))[:25]
    load_places_to_db(sample, db_session, deactivate_missing=False)
    first_count = db_session.scalar(text("SELECT count(*) FROM places"))

    load_places_to_db(sample, db_session, deactivate_missing=False)
    second_count = db_session.scalar(text("SELECT count(*) FROM places"))

    assert first_count == second_count
    dup_keys = db_session.execute(
        text("SELECT osm_type, osm_id FROM places GROUP BY osm_type, osm_id HAVING count(*) > 1")
    ).all()
    assert dup_keys == []


def test_SC06_place_missing_from_complete_run_is_deactivated(db_session: Session) -> None:
    """Implements @SC-06 @US-02 @FR-06: A place missing from a complete run is deactivated."""
    old_pavilion = {
        "osm_type": "way",
        "osm_id": 999000111,
        "name": "Old Pavilion",
        "category_code": "park",
        "lat": 41.045,
        "lon": 29.015,
        "popularity_score": 0.4,
        "hours_status": "default",
        "opening_hours_intervals": [],
        "fee_status": "default",
        "fees": [],
        "is_active": True,
    }
    survivor = {
        **old_pavilion,
        "osm_id": 999000112,
        "name": "Gülhane Parkı Test",
    }
    load_places_to_db([old_pavilion, survivor], db_session, incomplete_categories=set())
    load_places_to_db([survivor], db_session, incomplete_categories=set())

    row = db_session.execute(
        text("SELECT is_active FROM places WHERE osm_type = 'way' AND osm_id = 999000111")
    ).one()
    assert row.is_active is False


def test_SC06_place_missing_from_incomplete_run_stays_active(db_session: Session) -> None:
    """Implements @SC-06 @US-02 @FR-06: A place missing from an incomplete run stays active."""
    grand_bazaar = {
        "osm_type": "way",
        "osm_id": 999000221,
        "name": "Grand Bazaar",
        "category_code": "market",
        "lat": 41.0106,
        "lon": 28.9680,
        "popularity_score": 0.9,
        "hours_status": "default",
        "opening_hours_intervals": [],
        "fee_status": "default",
        "fees": [],
        "is_active": True,
    }
    park_place = {
        **grand_bazaar,
        "osm_id": 999000222,
        "name": "Yıldız Parkı Test",
        "category_code": "park",
    }
    load_places_to_db([grand_bazaar, park_place], db_session, incomplete_categories=set())
    stats = load_places_to_db([park_place], db_session, incomplete_categories={"market"})
    report = format_load_report(stats, {"market"})

    row = db_session.execute(
        text("SELECT is_active FROM places WHERE osm_type = 'way' AND osm_id = 999000221")
    ).one()
    assert row.is_active is True
    assert "market" in report
    assert "incomplete" in report.lower()
