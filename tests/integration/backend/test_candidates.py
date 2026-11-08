"""Integration tests for candidate place selection (WBS-4.2, DatabaseSchema.md §3.7c).

Verifies PostGIS spatial queries, interest matching across `category_code` and
`place_extra_categories` (Q-13), `removed_place_ids` / `required_place_ids` handling,
fee resolution in TRY with EUR conversion, and returning 30-60 suitable places.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.schemas.candidate import CandidateQueryParams, RouteConstraints
from app.services.candidates import select_candidates, select_candidates_for_route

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
        # Close pooled connections that cached PostGIS GIST operator OIDs via ST_DWithin
        # before test_migrations drops and recreates the PostGIS extension.
        engine.dispose()


def test_select_candidates_for_route_matches_extra_categories_and_constraints(
    db_session: Session,
) -> None:
    # Insert places: Topkapı (palace + extra museum), Arkeoloji (museum), Removed (museum),
    # Far (museum 13 km away), Required (park 12 km away)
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

    candidates = select_candidates_for_route(
        db_session,
        route_id,
        user_id=user_id,
        min_candidates=1,
        max_candidates=60,
        expand_radius_if_needed=False,
        eur_try_rate=Decimal("40.00"),
    )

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
        constraints=RouteConstraints(
            required_place_ids=[active_req_id, inactive_req_id]
        ),
        min_candidates=1,
        max_candidates=60,
    )
    candidates = select_candidates(db_session, params)
    candidate_ids = [c.id for c in candidates]

    assert active_req_id in candidate_ids
    req_candidate = next(c for c in candidates if c.id == active_req_id)
    assert req_candidate.is_required is True
    # Inactive required place is excluded from candidate list (FR-23)
    assert inactive_req_id not in candidate_ids


def test_select_candidates_returns_30_to_60_suitable_places(db_session: Session) -> None:
    # Seed 45 active museums/parks inside Istanbul
    for i in range(1, 46):
        lon = 28.95 + (i * 0.001)
        lat = 41.00 + (i * 0.001)
        pop = round(0.95 - (i * 0.01), 4)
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
        min_candidates=30,
        max_candidates=60,
    )
    candidates = select_candidates(db_session, params)
    assert 30 <= len(candidates) <= 60
    assert len(candidates) == 45
