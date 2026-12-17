"""Storing a text edit's plan with `replace_route_plan` (WBS-6.2, #144; Celil's function, #84).

A text edit can change the budget, the number of days and the interests (Q-85) besides the stops.
`replace_route_plan` takes them as optional parameters so that every column of the route changes
in its one flush: `version` goes up by exactly one (BR-10), the interests are replaced together
with the stops (delete, then insert), and a failure leaves the old ones once the caller rolls
back (NFR-05). Celil's conditions on #144 (12 Dec).
"""

import uuid
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

from app.models import Route, User
from app.saved_routes.service import replace_route_plan, stored_route
from app.schemas import route as route_format

pytestmark = pytest.mark.integration

STORED_BUDGET = Decimal("15000.00")  # `store_route`'s budget


def plan(place_ids: Sequence[int]) -> route_format.Route:
    """A checked route with one visit a day, one day per place."""
    return route_format.Route.model_validate(
        {
            "days": [
                {
                    "day_number": day,
                    "stops": [
                        {
                            "position": 1,
                            "kind": "visit",
                            "place_id": place_id,
                            "arrival_minute": 540,
                            "departure_minute": 600,
                            "cost_try": "300.00",
                            "explanation": None,
                        }
                    ],
                }
                for day, place_id in enumerate(place_ids, start=1)
            ],
            "total_cost_try": str(Decimal("800.00") * len(place_ids)),
            "total_travel_minutes": 0,
            "warnings": [],
        }
    )


def route_row(db: Session, route_id: uuid.UUID) -> Any:
    return db.execute(
        text("SELECT budget_try, day_count, version FROM routes WHERE id = :id"), {"id": route_id}
    ).one()


def interests(db: Session, route_id: uuid.UUID) -> list[str]:
    return sorted(
        db.scalars(
            text("SELECT category_code FROM route_interests WHERE route_id = :id"),
            {"id": route_id},
        )
    )


def stop_days(db: Session, route_id: uuid.UUID) -> list[int]:
    return list(
        db.scalars(
            text("SELECT day_number FROM route_stops WHERE route_id = :id ORDER BY day_number"),
            {"id": route_id},
        )
    )


@pytest.fixture
def places(db_session: Session) -> list[int]:
    return [add_place(db_session, f"Müze {number}") for number in range(1, 5)]


@pytest.fixture
def route(db_session: Session, make_user: Callable[..., Any], places: list[int]) -> Route:
    """A 3-day draft with the interest museum, at version 1."""
    elena = make_user("elena@example.com")
    return store_route(db_session, elena, [[visit(place_id)] for place_id in places[:3]])


def test_a_text_edit_raises_the_version_by_exactly_one(
    db_session: Session, route: Route, places: list[int]
) -> None:
    """BR-10: budget, days, interests and stops change together in one update of the row."""
    replace_route_plan(
        db_session,
        route,
        plan(places),
        budget_try=Decimal("9000.00"),
        day_count=4,
        route_interests=["museum", "park"],
    )

    row = route_row(db_session, route.id)
    assert (row.budget_try, row.day_count, row.version) == (Decimal("9000.00"), 4, 2)
    assert interests(db_session, route.id) == ["museum", "park"]
    assert stop_days(db_session, route.id) == [1, 2, 3, 4]


def test_fewer_days_are_stored_and_the_route_opens_with_them(
    db_session: Session, route: Route, places: list[int]
) -> None:
    replace_route_plan(db_session, route, plan(places[:2]), day_count=2)

    assert route_row(db_session, route.id).day_count == 2
    assert [day.day_number for day in stored_route(db_session, route).route.days] == [1, 2]


def test_without_the_new_parameters_the_trip_stays_as_it_was(
    db_session: Session, route: Route, places: list[int]
) -> None:
    replace_route_plan(db_session, route, plan(places[:3]))

    row = route_row(db_session, route.id)
    assert (row.budget_try, row.day_count, row.version) == (STORED_BUDGET, 3, 2)
    assert interests(db_session, route.id) == ["museum"]


def test_interests_replace_the_old_ones(
    db_session: Session, route: Route, places: list[int]
) -> None:
    """Q-85 adds a category, a weight of 0 can drop one: the stored list is the new one."""
    replace_route_plan(db_session, route, plan(places[:3]), route_interests=["park", "palace"])

    assert interests(db_session, route.id) == ["palace", "park"]
    assert stored_route(db_session, route).trip.interests == ["palace", "park"]


def test_an_interest_given_twice_is_stored_once(
    db_session: Session, route: Route, places: list[int]
) -> None:
    replace_route_plan(db_session, route, plan(places[:3]), route_interests=["park", "park"])

    assert interests(db_session, route.id) == ["park"]


def test_no_interest_is_refused_before_anything_changes(
    db_session: Session, route: Route, places: list[int]
) -> None:
    """A route always has an interest, as the trip request (`interests_empty`)."""
    with pytest.raises(ValueError, match="interest"):
        replace_route_plan(db_session, route, plan(places[:3]), route_interests=[])

    assert route_row(db_session, route.id).version == 1
    assert interests(db_session, route.id) == ["museum"]


@pytest.mark.parametrize("day_count", [2, 4])
def test_a_day_count_other_than_the_plans_is_refused_before_anything_changes(
    db_session: Session, route: Route, places: list[int], day_count: int
) -> None:
    with pytest.raises(ValueError, match="day"):
        replace_route_plan(db_session, route, plan(places[:3]), day_count=day_count)

    row = route_row(db_session, route.id)
    assert (row.day_count, row.version) == (3, 1)
    assert stop_days(db_session, route.id) == [1, 2, 3]


def test_a_plan_with_another_number_of_days_is_refused_without_a_day_count(
    db_session: Session, route: Route, places: list[int]
) -> None:
    """Deniz on #164: without `day_count` the plan must have the route's number of days."""
    with pytest.raises(ValueError, match="day"):
        replace_route_plan(db_session, route, plan(places[:2]))

    row = route_row(db_session, route.id)
    assert (row.day_count, row.version) == (3, 1)
    assert stop_days(db_session, route.id) == [1, 2, 3]


def test_a_failure_leaves_the_old_interests_once_the_caller_rolls_back(
    engine: Engine, session: Session, make_traveler: Callable[[], User]
) -> None:
    """NFR-05: an unknown category fails the flush; the rollback brings back every old row.

    Committed data and a real rollback (not the shared test session).
    """
    place_ids = [add_place(session, f"Müze {number}") for number in range(1, 3)]
    route = store_route(session, make_traveler(), [[visit(place_id)] for place_id in place_ids])
    session.commit()

    try:
        with pytest.raises(IntegrityError) as caught:
            replace_route_plan(
                session,
                route,
                plan(place_ids),
                budget_try=Decimal("9000.00"),
                route_interests=["museum", "no_such_category"],
            )
        session.rollback()

        assert caught.value.orig.diag.constraint_name == (  # type: ignore[union-attr]
            "fk_route_interests_category_code_categories"
        )
        row = route_row(session, route.id)
        assert (row.budget_try, row.version) == (STORED_BUDGET, 1)
        assert interests(session, route.id) == ["museum"]
        assert stop_days(session, route.id) == [1, 2]
    finally:
        session.rollback()
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM routes WHERE id = :id"), {"id": route.id})
            connection.execute(text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": place_ids})
