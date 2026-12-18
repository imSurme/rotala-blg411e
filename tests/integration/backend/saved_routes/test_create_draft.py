"""Storing a generated route as the traveler's new draft (#92; step 2.4 of route generation).

FR-27 (every generated route is stored at once as a draft owned by the traveler), FR-60 (it is
listed with the drafts), FR-64 and BR-07 (each generation deletes drafts unchanged for 7 days,
never saved routes) and NFR-05 (all or nothing). WBS-4.4 calls `create_draft` and commits.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route

from app.models import User
from app.saved_routes.service import create_draft
from app.schemas import route as route_format
from app.schemas.trip import TripRequest

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)
START = date.today() + timedelta(days=30)  # the trip request refuses a past date
HOTEL = {"name": "Hotel Sultanahmet", "lat": 41.0055, "lon": 28.9768}


def trip(**changes: Any) -> TripRequest:
    data: dict[str, Any] = {
        "start_date": START.isoformat(),
        "day_count": 2,
        "budget_try": "15000",
        "budget_level": "mid_range",
        "pace": "relaxed",
        "visitor_type": "citizen",
        "interests": ["palace", "museum"],
        "accommodation": HOTEL,
    } | changes
    return TripRequest.model_validate(data)


VISIT: dict[str, Any] = {
    "position": 1,
    "kind": "visit",
    "arrival_minute": 560,
    "departure_minute": 680,
    "travel_minutes_from_previous": 20,
    "travel_mode": "walking",
    "cost_try": "600.00",
}
MEAL: dict[str, Any] = {
    "position": 2,
    "kind": "meal",
    "label": "Lunch",
    "arrival_minute": 720,
    "departure_minute": 780,
    "travel_minutes_from_previous": 5,
    "travel_mode": "walking",
    "cost_try": "800.00",
}
# One warning of each reach: a stop, a whole day and the whole route (stored without nulls).
WARNINGS = [
    {"code": "HOURS_UNVERIFIED", "day": 1, "position": 1},
    {"code": "DAY_OVERLOADED", "day": 1},
    {"code": "BUDGET_INCOMPLETE"},
]


def plan(first: int, second: int, *, days: int = 2) -> route_format.Route:
    """A checked route as the route engine returns it: one visit and lunch per day."""
    place_ids = [first, second]
    return route_format.Route.model_validate(
        {
            "days": [
                {
                    "day_number": day,
                    "stops": [
                        VISIT
                        | {"place_id": place_ids[day - 1], "explanation": f"Explanation {day}."},
                        MEAL,
                    ],
                }
                for day in range(1, days + 1)
            ],
            "total_cost_try": "4200.00",
            "total_travel_minutes": 50,
            "warnings": WARNINGS,
        }
    )


@pytest.fixture
def places(db_session: Session) -> tuple[int, int]:
    topkapi = add_place(db_session, "Topkapı Sarayı", category="palace", lat=41.0115, lon=28.9834)
    museum = add_place(db_session, "İstanbul Arkeoloji Müzeleri", lat=41.0117, lon=28.9813)
    return topkapi, museum


def route_row(db: Session, route_id: uuid.UUID) -> Any:
    return db.execute(
        text(
            "SELECT user_id, status, title, start_date, day_count, budget_try, budget_level, pace,"
            " visitor_type, accommodation_name,"
            " ST_Y(accommodation_location::geometry) AS lat,"
            " ST_X(accommodation_location::geometry) AS lon,"
            " constraints, total_cost_try, total_travel_minutes, warnings, version"
            " FROM routes WHERE id = :id"
        ),
        {"id": route_id},
    ).one()


def test_stores_the_trip_and_the_route_as_a_draft_of_the_traveler(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    elena = make_user("elena@example.com")

    stored = create_draft(db_session, elena, trip(), plan(*places), now=NOW)

    row = route_row(db_session, stored.id)
    assert row.user_id == elena.id
    assert (row.status, row.title, row.version) == ("draft", None, 1)
    assert (row.start_date, row.day_count, row.budget_try) == (START, 2, Decimal("15000.00"))
    assert (row.budget_level, row.pace, row.visitor_type) == ("mid_range", "relaxed", "citizen")
    assert (row.accommodation_name, row.lat, row.lon) == (HOTEL["name"], HOTEL["lat"], HOTEL["lon"])
    assert row.constraints == {}
    assert (row.total_cost_try, row.total_travel_minutes) == (Decimal("4200.00"), 50)
    assert row.warnings == WARNINGS

    interests = db_session.scalars(
        text("SELECT category_code FROM route_interests WHERE route_id = :id"), {"id": stored.id}
    ).all()
    assert sorted(interests) == ["museum", "palace"]

    stops = db_session.execute(
        text(
            "SELECT day_number, position, kind, place_id, label, arrival_minute,"
            " departure_minute, travel_minutes_from_previous, travel_mode, cost_try, explanation"
            " FROM route_stops WHERE route_id = :id ORDER BY day_number, position"
        ),
        {"id": stored.id},
    ).all()
    expected = [
        # The dish of a meal break is chosen when the route is read, never stored (CR-06).
        (day.day_number, *stop.model_dump(exclude={"suggestion"}).values())
        for day in plan(*places).days
        for stop in day.stops
    ]
    assert [tuple(stop) for stop in stops] == expected


def test_returns_what_opening_the_route_returns(
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    api_client: TestClient,
    places: tuple[int, int],
) -> None:
    # The 201 of route generation sends this, so it must equal GET /api/v1/routes/{id}.
    elena = make_user("elena@example.com")

    stored = create_draft(db_session, elena, trip(), plan(*places), now=NOW)

    response = api_client.get(
        f"/api/v1/routes/{stored.id}", headers={"Authorization": f"Bearer {issue_token(elena.id)}"}
    )
    assert response.status_code == 200
    assert response.json() == stored.model_dump(mode="json")
    assert stored.trip.interests == ["museum", "palace"]  # in the order categories are shown


def test_the_new_draft_is_listed_with_the_drafts(
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    api_client: TestClient,
    places: tuple[int, int],
) -> None:
    elena = make_user("elena@example.com")

    stored = create_draft(db_session, elena, trip(), plan(*places), now=NOW)

    listed = api_client.get(
        "/api/v1/routes", headers={"Authorization": f"Bearer {issue_token(elena.id)}"}
    ).json()
    assert [route["id"] for route in listed["drafts"]] == [str(stored.id)]
    assert listed["saved"] == []


def test_without_accommodation_none_is_stored(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    elena = make_user("elena@example.com")

    stored = create_draft(db_session, elena, trip(accommodation=None), plan(*places), now=NOW)

    row = route_row(db_session, stored.id)
    assert (row.accommodation_name, row.lat, row.lon) == (None, None, None)
    assert stored.trip.accommodation is None


def test_a_map_pin_without_a_name_is_stored(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    elena = make_user("elena@example.com")
    pin = {"lat": HOTEL["lat"], "lon": HOTEL["lon"]}

    stored = create_draft(db_session, elena, trip(accommodation=pin), plan(*places), now=NOW)

    row = route_row(db_session, stored.id)
    assert (row.accommodation_name, row.lat, row.lon) == (None, pin["lat"], pin["lon"])
    assert stored.trip.accommodation is not None
    assert (stored.trip.accommodation.name, stored.trip.accommodation.lat) == (None, pin["lat"])


def test_keeps_the_travelers_other_drafts(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    # No one-draft rule: drafts stay until saved or unchanged for 7 days (İbrahim on #64).
    elena = make_user("elena@example.com")
    earlier = store_route(db_session, elena, [[LUNCH]], updated_at=NOW - timedelta(days=1))

    stored = create_draft(db_session, elena, trip(), plan(*places), now=NOW)

    owned = db_session.scalars(
        text("SELECT id FROM routes WHERE user_id = :u"), {"u": elena.id}
    ).all()
    assert stored.id != earlier.id
    assert set(owned) == {earlier.id, stored.id}


def test_deletes_any_travelers_expired_drafts_and_keeps_saved_routes(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    elena, caner = make_user("elena@example.com"), make_user("caner@example.com")
    expired = store_route(db_session, caner, [[LUNCH]], updated_at=NOW - timedelta(days=8))
    recent = store_route(db_session, caner, [[LUNCH]], updated_at=NOW - timedelta(days=6))
    saved = store_route(
        db_session, caner, [[LUNCH]], title="Old plan", updated_at=NOW - timedelta(days=30)
    )

    create_draft(db_session, elena, trip(), plan(*places), now=NOW)

    left = set(
        db_session.scalars(text("SELECT id FROM routes WHERE user_id = :u"), {"u": caner.id})
    )
    assert left == {recent.id, saved.id}
    assert expired.id not in left


def test_a_route_with_another_day_count_is_refused_before_anything_changes(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    elena = make_user("elena@example.com")
    expired = store_route(db_session, elena, [[LUNCH]], updated_at=NOW - timedelta(days=8))

    with pytest.raises(ValueError, match="2 days"):
        create_draft(db_session, elena, trip(day_count=2), plan(*places, days=1), now=NOW)

    owned = db_session.scalars(
        text("SELECT id FROM routes WHERE user_id = :u"), {"u": elena.id}
    ).all()
    assert owned == [expired.id]  # no new draft, and the cleanup did not run


def test_a_day_without_a_visit_is_refused_before_anything_changes(
    db_session: Session, make_user: Callable[..., Any], places: tuple[int, int]
) -> None:
    # BR-04: every day has 1 to 13 visits; a day with only lunch is not a stored route.
    elena = make_user("elena@example.com")
    expired = store_route(db_session, elena, [[LUNCH]], updated_at=NOW - timedelta(days=8))
    lunch_only = plan(*places).model_copy(deep=True)
    lunch_only.days[1].stops = [lunch_only.days[1].stops[1].model_copy(update={"position": 1})]

    with pytest.raises(ValueError, match="day 2"):
        create_draft(db_session, elena, trip(), lunch_only, now=NOW)

    owned = db_session.scalars(
        text("SELECT id FROM routes WHERE user_id = :u"), {"u": elena.id}
    ).all()
    assert owned == [expired.id]


def test_a_failing_step_leaves_nothing_once_the_caller_rolls_back(
    session: Session, make_traveler: Callable[[], User]
) -> None:
    """NFR-05: create_draft does not commit, so the caller's rollback undoes the whole step.

    Committed data and a real rollback (not the shared test session): the cleanup of an expired
    draft must come back too.
    """
    elena = make_traveler()
    expired = store_route(session, make_traveler(), [[LUNCH]], updated_at=NOW - timedelta(days=8))
    session.commit()
    unknown_place = 2_000_000_000

    with pytest.raises(IntegrityError) as caught:
        create_draft(session, elena, trip(), plan(unknown_place, unknown_place + 1), now=NOW)
    session.rollback()

    assert caught.value.orig.diag.constraint_name == "fk_route_stops_place_id_places"  # type: ignore[union-attr]

    assert (
        session.scalars(text("SELECT id FROM routes WHERE user_id = :u"), {"u": elena.id}).all()
        == []
    )
    assert (
        session.scalar(text("SELECT count(*) FROM routes WHERE id = :id"), {"id": expired.id}) == 1
    )


def test_nothing_is_visible_to_others_before_the_caller_commits(
    engine: Engine, session: Session, make_traveler: Callable[[], User]
) -> None:
    """NFR-05: create_draft commits nothing itself; the caller's one commit makes it all visible."""
    elena = make_traveler()
    expired = store_route(session, make_traveler(), [[LUNCH]], updated_at=NOW - timedelta(days=8))
    first = add_place(session, "Topkapı Sarayı", category="palace", lat=41.0115, lon=28.9834)
    second = add_place(session, "İstanbul Arkeoloji Müzeleri", lat=41.0117, lon=28.9813)
    session.commit()

    def seen_by_another_connection() -> tuple[int, int]:
        with engine.connect() as other:
            drafts = other.scalar(
                text("SELECT count(*) FROM routes WHERE user_id = :u"), {"u": elena.id}
            )
            old = other.scalar(
                text("SELECT count(*) FROM routes WHERE id = :id"), {"id": expired.id}
            )
            return drafts, old

    try:
        create_draft(session, elena, trip(), plan(first, second), now=NOW)
        assert seen_by_another_connection() == (0, 1)  # not committed: nothing has changed yet

        session.commit()
        assert seen_by_another_connection() == (1, 0)
    finally:
        session.rollback()
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM routes WHERE user_id = :u"), {"u": elena.id})
            connection.execute(
                text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": [first, second]}
            )
