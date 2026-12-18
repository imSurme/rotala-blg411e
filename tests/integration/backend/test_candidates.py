"""Integration tests for candidate place selection (WBS-4.2, FR-15, FR-22, FR-23, BR-01).

Verifies PostGIS spatial queries, interest matching across `category_code` and
`place_extra_categories` (Q-13), `removed_place_ids` / `required_place_ids` handling,
mandatory `user_id` route ownership (FR-15), dynamic TRY fee conversion from `EUR_TRY_RATE`
(BR-01, NFR-28), and city-wide ranking returning 30-60 suitable places (FR-22).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.candidates import select_candidates, select_candidates_for_route
from app.core.config import get_settings
from app.schemas.candidate import CandidateQueryParams, RouteConstraints

pytestmark = pytest.mark.integration


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """Run each test inside a rolled-back transaction."""
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            session = Session(bind=connection, join_transaction_mode="create_savepoint")
            try:
                yield session
            finally:
                session.close()
                transaction.rollback()
    finally:
        # Close pooled connections that cached PostGIS operator OIDs before test_migrations
        # drops and recreates the PostGIS extension.
        engine.dispose()


def test_select_candidates_for_route_matches_extra_categories_constraints_and_ownership(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    topkapi_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, visit_minutes, hours_status, fee_status, is_active)"
            " VALUES ('relation', 1, 'Topkapı Sarayı', 'palace',"
            " ST_SetSRID(ST_MakePoint(28.9834, 41.0115), 4326)::geography,"
            " 0.97, 180, 'osm', 'osm', true) RETURNING id"
        )
    )
    db_session.execute(
        text("INSERT INTO place_extra_categories VALUES (:pid, 'museum')"),
        {"pid": topkapi_id},
    )
    db_session.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
            " VALUES (:pid, 'foreign', 50.00, 'EUR')"
        ),
        {"pid": topkapi_id},
    )
    # Topkapı open Mon (0) and Wed-Sun (2..6), closed Tue (1) with real 'osm' hours (Issue #26)
    for day in (0, 2, 3, 4, 5, 6):
        db_session.execute(
            text(
                "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
                " VALUES (:pid, :day, 540, 1080)"
            ),
            {"pid": topkapi_id, "day": day},
        )

    arkeoloji_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 2, 'Arkeoloji Müzeleri', 'museum',"
            " ST_SetSRID(ST_MakePoint(28.9813, 41.0117), 4326)::geography,"
            " 0.85, 'default', 'unknown', true) RETURNING id"
        )
    )

    removed_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 3, 'Removed Museum', 'museum',"
            " ST_SetSRID(ST_MakePoint(28.9750, 41.0100), 4326)::geography,"
            " 0.90, 'default', 'unknown', true) RETURNING id"
        )
    )

    required_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 4, 'Emirgan Korusu', 'park',"
            " ST_SetSRID(ST_MakePoint(29.0560, 41.1080), 4326)::geography,"
            " 0.75, 'default', 'default', true) RETURNING id"
        )
    )

    user_id = db_session.scalar(
        text(
            "INSERT INTO users (email, password_hash)"
            " VALUES ('traveler@example.com', 'argon2id$hash') RETURNING id"
        )
    )
    route_id = db_session.scalar(
        text(
            "INSERT INTO routes (user_id, start_date, day_count, budget_try, budget_level,"
            " pace, visitor_type, accommodation_name, accommodation_location, constraints)"
            " VALUES (:u, DATE '2026-12-26', 3, 5000, 'mid_range', 'normal', 'foreign',"
            " 'Sultanahmet Hotel', ST_SetSRID(ST_MakePoint(28.9784, 41.0082), 4326)::geography,"
            " CAST(:c AS jsonb)) RETURNING id"
        ),
        {
            "u": user_id,
            "c": f'{{"removed_place_ids": [{removed_id}], "required_place_ids": [{required_id}]}}',
        },
    )
    db_session.execute(
        text("INSERT INTO route_interests VALUES (:r, 'museum')"),
        {"r": route_id},
    )

    # Dynamic EUR_TRY_RATE read from Settings at call time (BR-01, NFR-28)
    monkeypatch.setenv("EUR_TRY_RATE", "40.00")
    get_settings.cache_clear()
    try:
        candidates = select_candidates_for_route(
            db_session,
            route_id,
            user_id=user_id,
            max_candidates=60,
        )
    finally:
        get_settings.cache_clear()

    assert [c.id for c in candidates] == [required_id, topkapi_id, arkeoloji_id]
    assert candidates[0].is_required is True
    assert candidates[0].district == "Sarıyer"
    assert candidates[0].estimated_fee_try == Decimal("0.00")  # park default_fee_try = 0
    assert candidates[1].district == "Fatih"
    assert candidates[1].closed_weekdays == ["Tuesday"]  # hours_status = 'osm'
    assert candidates[1].estimated_fee_try == Decimal("2000.00")  # 50 EUR * 40.00
    assert candidates[2].closed_weekdays == []  # hours_status = 'default' -> []
    assert candidates[2].visit_minutes == 90  # museum default_visit_minutes

    # Route ownership check (FR-15, DatabaseSchema.md §4.2): wrong user gets ValueError
    with pytest.raises(ValueError, match="not found"):
        select_candidates_for_route(
            db_session,
            route_id,
            user_id=uuid.uuid4(),
        )


def test_select_candidates_required_place_inside_interests_and_inactive_required_place(
    db_session: Session,
) -> None:
    # FR-23: A required place inside the chosen interests is included as required.
    # An inactive required place is NOT selected as a candidate.
    active_req_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 101, 'Active Required Museum', 'museum',"
            " ST_SetSRID(ST_MakePoint(28.98, 41.01), 4326)::geography,"
            " 0.60, 'default', 'unknown', true) RETURNING id"
        )
    )
    inactive_req_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 102, 'Inactive Closed Museum', 'museum',"
            " ST_SetSRID(ST_MakePoint(28.98, 41.01), 4326)::geography,"
            " 0.95, 'default', 'unknown', false) RETURNING id"
        )
    )

    params = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[active_req_id, inactive_req_id]),
        max_candidates=60,
    )
    candidates = select_candidates(db_session, params)
    candidate_ids = [c.id for c in candidates]

    assert active_req_id in candidate_ids
    req_candidate = next(c for c in candidates if c.id == active_req_id)
    assert req_candidate.is_required is True
    # Inactive required place is excluded from candidate list (FR-23)
    assert inactive_req_id not in candidate_ids


def test_select_candidates_ranks_citywide_and_caps_at_60_suitable_places(
    db_session: Session,
) -> None:
    # Seed 70 active museums across Istanbul (close and far) and verify top 60 returned (FR-22)
    for i in range(1, 71):
        lon = 28.85 + (i * 0.003)
        lat = 40.98 + (i * 0.001)
        pop = round(0.98 - (i * 0.01), 4)
        db_session.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
                " popularity_score, hours_status, fee_status, is_active)"
                " VALUES ('node', :oid, :name, 'museum',"
                " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,"
                " :pop, 'default', 'unknown', true)"
            ),
            {"oid": 1000 + i, "name": f"Museum {i}", "lon": lon, "lat": lat, "pop": pop},
        )

    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.9784,
        accommodation_lat=41.0082,
        constraints=RouteConstraints(),
        max_candidates=60,
    )
    candidates = select_candidates(db_session, params)
    assert 30 <= len(candidates) <= 60
    assert len(candidates) == 60


def test_select_candidates_keeps_unknown_fee_status_null_despite_zero_category_default(
    db_session: Session,
) -> None:
    # Q-59 (FR-04, FR-35, BR-01): a place with fee_status='unknown' and no place_fees rows
    # must return estimated_fee_try=None even when its category default_fee_try is 0.00 (park).
    default_park_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 201, 'Free Default Park', 'park',"
            " ST_SetSRID(ST_MakePoint(28.9810, 41.0130), 4326)::geography,"
            " 0.70, 'default', 'default', true) RETURNING id"
        )
    )
    unknown_paid_park_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 202, 'Paid Unknown Park', 'park',"
            " ST_SetSRID(ST_MakePoint(28.9900, 41.0200), 4326)::geography,"
            " 0.72, 'default', 'unknown', true) RETURNING id"
        )
    )
    verified_paid_park_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 203, 'Verified Paid Park', 'park',"
            " ST_SetSRID(ST_MakePoint(28.9950, 41.0250), 4326)::geography,"
            " 0.74, 'default', 'verified', true) RETURNING id"
        )
    )
    db_session.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency,"
            " is_synthetic, source_url, checked_at)"
            " VALUES (:pid, 'standard', 120.00, 'TRY', false,"
            " 'https://example.com/park-fees', DATE '2026-11-28')"
        ),
        {"pid": verified_paid_park_id},
    )
    unknown_with_own_fee_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 204, 'Unknown Status With Standard Fee', 'park',"
            " ST_SetSRID(ST_MakePoint(28.9960, 41.0260), 4326)::geography,"
            " 0.71, 'default', 'unknown', true) RETURNING id"
        )
    )
    db_session.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
            " VALUES (:pid, 'standard', 95.00, 'TRY')"
        ),
        {"pid": unknown_with_own_fee_id},
    )
    unknown_foreign_only_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 205, 'Unknown Status Foreign Only', 'park',"
            " ST_SetSRID(ST_MakePoint(28.9970, 41.0270), 4326)::geography,"
            " 0.73, 'default', 'unknown', true) RETURNING id"
        )
    )
    db_session.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
            " VALUES (:pid, 'foreign', 250.00, 'TRY')"
        ),
        {"pid": unknown_foreign_only_id},
    )

    foreign_candidates = select_candidates(
        db_session,
        CandidateQueryParams(interests=["park"], visitor_type="foreign", max_candidates=60),
    )
    foreign_by_id = {c.id: c for c in foreign_candidates}

    assert foreign_by_id[default_park_id].estimated_fee_try == Decimal("0.00")
    assert foreign_by_id[unknown_paid_park_id].estimated_fee_try is None
    assert foreign_by_id[unknown_paid_park_id].fee_status == "unknown"
    assert foreign_by_id[verified_paid_park_id].estimated_fee_try == Decimal("120.00")
    # Own place_fees row wins even when fee_status='unknown' (DatabaseSchema.md v1.5 §3.7 b)
    assert foreign_by_id[unknown_with_own_fee_id].estimated_fee_try == Decimal("95.00")
    assert foreign_by_id[unknown_foreign_only_id].estimated_fee_try == Decimal("250.00")

    # Citizen query with only a 'foreign' row and fee_status='unknown' stays NULL, not park's 0.00
    citizen_candidates = select_candidates(
        db_session,
        CandidateQueryParams(interests=["park"], visitor_type="citizen", max_candidates=60),
    )
    citizen_by_id = {c.id: c for c in citizen_candidates}
    assert citizen_by_id[unknown_foreign_only_id].estimated_fee_try is None
    assert citizen_by_id[default_park_id].estimated_fee_try == Decimal("0.00")


def test_select_candidates_resolves_gateless_historic_default_to_zero_and_gated_unknown_to_none(
    db_session: Session,
) -> None:
    # CR-14 (#195): historic has default_fee_try=NULL; gateless open-air monuments with
    # fee_status='default' resolve to 0.00 TRY while gated historic places with
    # fee_status='unknown' stay NULL.
    gateless_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 206, 'Dikilitaş', 'historic',"
            " ST_SetSRID(ST_MakePoint(28.9755, 41.0059), 4326)::geography,"
            " 0.85, 'default', 'default', true) RETURNING id"
        )
    )
    gated_id = db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status, is_active)"
            " VALUES ('way', 207, 'Yedikule Zindanları', 'historic',"
            " ST_SetSRID(ST_MakePoint(28.9234, 40.9931), 4326)::geography,"
            " 0.82, 'default', 'unknown', true) RETURNING id"
        )
    )

    candidates = select_candidates(
        db_session,
        CandidateQueryParams(interests=["historic"], visitor_type="foreign", max_candidates=60),
    )
    by_id = {c.id: c for c in candidates}
    assert by_id[gateless_id].estimated_fee_try == Decimal("0.00")
    assert by_id[gateless_id].fee_status == "default"
    assert by_id[gated_id].estimated_fee_try is None
    assert by_id[gated_id].fee_status == "unknown"


def test_select_candidates_caps_district_at_20_and_backfills_when_needed(
    db_session: Session,
) -> None:
    # FR-22 (CR-10): a district with >20 qualifying places gives at most 20 when other districts
    # can fill the candidate list, and >20 via overflow backfill when they cannot.
    for i in range(1, 26):
        db_session.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, address, category_code, location,"
                " popularity_score, hours_status, fee_status, is_active)"
                " VALUES ('node', :oid, :name, 'Fatih', 'museum',"
                " ST_SetSRID(ST_MakePoint(28.9784, 41.0082), 4326)::geography,"
                " :pop, 'default', 'unknown', true)"
            ),
            {"oid": 2000 + i, "name": f"Fatih Museum {i}", "pop": round(0.95 - i * 0.01, 4)},
        )
    for i in range(1, 11):
        db_session.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, address, category_code, location,"
                " popularity_score, hours_status, fee_status, is_active)"
                " VALUES ('node', :oid, :name, 'Beyoğlu', 'museum',"
                " ST_SetSRID(ST_MakePoint(28.9754, 41.0303), 4326)::geography,"
                " :pop, 'default', 'unknown', true)"
            ),
            {"oid": 2100 + i, "name": f"Beyoglu Museum {i}", "pop": round(0.55 - i * 0.01, 4)},
        )
    for i in range(1, 11):
        db_session.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, address, category_code, location,"
                " popularity_score, hours_status, fee_status, is_active)"
                " VALUES ('node', :oid, :name, 'Kadıköy', 'museum',"
                " ST_SetSRID(ST_MakePoint(29.0250, 40.9900), 4326)::geography,"
                " :pop, 'default', 'unknown', true)"
            ),
            {"oid": 2200 + i, "name": f"Kadikoy Museum {i}", "pop": round(0.40 - i * 0.01, 4)},
        )

    # Multi-district fill (35 slots): 20 Fatih + 10 Beyoğlu + 5 Kadıköy (Fatih #21..#25 skipped)
    capped = select_candidates(
        db_session,
        CandidateQueryParams(interests=["museum"], max_candidates=35),
    )
    assert len(capped) == 35
    assert sum(1 for c in capped if c.district == "Fatih") == 20
    assert sum(1 for c in capped if c.district == "Beyoğlu") == 10
    assert sum(1 for c in capped if c.district == "Kadıköy") == 5

    # Overflow backfill (45 slots == all 45 places): Fatih backfills to all 25
    backfilled = select_candidates(
        db_session,
        CandidateQueryParams(interests=["museum"], max_candidates=45),
    )
    assert len(backfilled) == 45
    assert sum(1 for c in backfilled if c.district == "Fatih") == 25
    assert [c.score for c in backfilled] == sorted((c.score for c in backfilled), reverse=True)
