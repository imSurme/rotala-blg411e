"""Moving a visit, `POST /api/v1/routes/{id}/visits/{place_id}/move` (WBS-7.1, #73).

FR-51, FR-53 and FR-43: the visit swaps places with the previous or next visit of its day (meal
breaks do not count and are placed again, FR-37); the new order is kept even when a visit is now
closed, which only gets a warning (`@SC-03`); every visit keeps its explanation and planned cost.
The first visit cannot move up and the last cannot move down (UC-06 A3).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    PLANNED_COSTS,
    ROUTE_PLACES,
    TEXTS,
    assert_day_plan,
    assert_field_error,
    assert_totals,
    day_warnings,
    move_visit,
    ok,
    route_warnings,
    snapshot,
    stop_of,
    stored_constraints,
    visits,
    warnings_by_place,
)

from app.models import Route

pytestmark = pytest.mark.integration


def test_moving_a_visit_up_keeps_the_new_order_and_recalculates_the_day(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    p = places
    constraints = stored_constraints(db_session, route.id)

    body = ok(move_visit(client, route.id, p["spice_bazaar"], "up", 1, as_elena))

    assert body["version"] == 2
    assert visits(body)[1] == [p["spice_bazaar"], p["archaeology"]]
    assert_day_plan(body, minutes, keys)
    _, bazaar = stop_of(body, p["spice_bazaar"])
    _, museums = stop_of(body, p["archaeology"])
    assert (bazaar["arrival_minute"], bazaar["departure_minute"]) == (540, 630)
    assert (museums["travel_minutes_from_previous"], museums["travel_mode"]) == (11, "walking")
    assert (museums["arrival_minute"], museums["departure_minute"]) == (641, 701)
    assert_totals(body)
    # The museums now arrive after their last entry (10:00), though they are open until 17:00:
    # closed, but not moved back. The bazaar's stale PLACE_CLOSED (day 2, position 3) is gone.
    assert warnings_by_place(body) == {
        p["hagia_sophia"]: {"PRAYER_TIMES"},
        p["hammam"]: {"FEE_SYNTHETIC"},
        p["archaeology"]: {"PLACE_CLOSED", "FEE_UNKNOWN"},
    }
    assert day_warnings(body) == set()
    assert route_warnings(body) == {"BUDGET_INCOMPLETE"}
    assert stored_constraints(db_session, route.id) == constraints


@pytest.mark.parametrize(
    ("place", "direction"), [("hagia_sophia", "up"), ("topkapi", "down")], ids=["up", "down"]
)
def test_two_visits_swap_across_a_meal_break(
    client: TestClient,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
    place: str,
    direction: str,
) -> None:
    """Day 1 is Topkapı, lunch, Hagia Sophia, the hammam, dinner; lunch does not count."""
    p = places

    body = ok(move_visit(client, route.id, p[place], direction, 1, as_elena))

    assert visits(body) == [
        [p["hagia_sophia"], p["topkapi"], p["hammam"]],
        [p["archaeology"], p["spice_bazaar"]],
        [p["galata"]],
    ]
    assert_day_plan(body, minutes, keys)  # one lunch and one dinner a day, placed again
    _, hagia_sophia = stop_of(body, p["hagia_sophia"])
    _, topkapi = stop_of(body, p["topkapi"])
    assert (hagia_sophia["arrival_minute"], hagia_sophia["departure_minute"]) == (540, 600)
    assert (topkapi["travel_minutes_from_previous"], topkapi["arrival_minute"]) == (6, 606)
    assert_totals(body)


@pytest.mark.parametrize(
    ("place", "direction"),
    [("hagia_sophia", "up"), ("spice_bazaar", "up"), ("hammam", "up")],
    ids=["across a meal break", "within a day", "the synthetic fee"],
)
def test_every_visit_keeps_its_explanation_and_planned_cost(
    client: TestClient,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    direction: str,
) -> None:
    body = ok(move_visit(client, route.id, places[place], direction, 1, as_elena))

    kept = {
        key: (
            stop_of(body, places[key])[1]["explanation"],
            stop_of(body, places[key])[1]["cost_try"],
        )
        for key in ROUTE_PLACES
    }
    assert kept == {key: (TEXTS[key], PLANNED_COSTS[key]) for key in ROUTE_PLACES}


@pytest.mark.parametrize(
    ("place", "direction"),
    [
        ("topkapi", "up"),
        ("hammam", "down"),  # dinner comes after it, but meal breaks do not count
        ("archaeology", "up"),
        ("spice_bazaar", "down"),
        ("galata", "up"),
        ("galata", "down"),
    ],
)
def test_the_first_visit_cannot_move_up_and_the_last_cannot_move_down(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    direction: str,
) -> None:
    before = snapshot(db_session, route.id)

    response = move_visit(client, route.id, places[place], direction, 1, as_elena)

    assert_field_error(response, ["body", "direction"], "cannot_move")
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("place", ["pera", "grand_bazaar", "unknown"])
def test_a_place_that_is_not_in_the_route_cannot_move(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
) -> None:
    before = snapshot(db_session, route.id)

    response = move_visit(client, route.id, places.get(place, 999_999_999), "up", 1, as_elena)

    assert_field_error(response, ["path", "place_id"], "place_not_in_route")
    assert snapshot(db_session, route.id) == before
