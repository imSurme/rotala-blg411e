"""Removing a visit, `DELETE /api/v1/routes/{id}/visits/{place_id}?version=` (WBS-7.1, #73).

FR-50, FR-53 and BR-06: the visit is gone, the rest is recalculated in the traveler's order (times,
legs, meal breaks, totals, warnings), and the place moves from the required to the removed
places. The only visit of a day cannot be removed (UC-06 A4, `@SC-03`).
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    WALKING_LIMIT,
    assert_day_plan,
    assert_field_error,
    assert_totals,
    day_warnings,
    ok,
    remove_visit,
    route_warnings,
    snapshot,
    stop_of,
    stored_constraints,
    visits,
    warnings_by_place,
)

from app.models import Route

pytestmark = pytest.mark.integration


def test_a_removed_visit_is_gone_and_the_route_is_recalculated(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    p = places

    body = ok(remove_visit(client, route.id, p["hammam"], 1, as_elena))

    assert body["version"] == 2
    assert visits(body) == [
        [p["topkapi"], p["hagia_sophia"]],
        [p["archaeology"], p["spice_bazaar"]],
        [p["galata"]],
    ]
    assert_day_plan(body, minutes, keys)
    _, topkapi = stop_of(body, p["topkapi"])
    _, hagia_sophia = stop_of(body, p["hagia_sophia"])
    assert (topkapi["arrival_minute"], topkapi["departure_minute"]) == (540, 660)
    assert hagia_sophia["travel_minutes_from_previous"] == 6
    assert_totals(body)
    # 1500 + 0 + (unknown) + 0 + 950 planned, plus 3 days of meals (2000) and transport (500).
    assert Decimal(body["route"]["total_cost_try"]) == Decimal("9950.00")
    # The hammam's FEE_SYNTHETIC went with it and the stale PLACE_CLOSED of the Spice Bazaar is
    # gone; the other warnings are computed again at their new positions.
    assert warnings_by_place(body) == {
        p["hagia_sophia"]: {"PRAYER_TIMES"},
        p["archaeology"]: {"FEE_UNKNOWN"},
    }
    assert day_warnings(body) == set()
    assert route_warnings(body) == {"BUDGET_INCOMPLETE"}
    assert snapshot(db_session, route.id)["route"]["version"] == 2


def test_the_removed_place_moves_to_the_removed_places(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    ok(remove_visit(client, route.id, places["hammam"], 1, as_elena))

    constraints = stored_constraints(db_session, route.id)
    assert sorted(constraints["removed_place_ids"]) == sorted(
        [places["grand_bazaar"], places["hammam"]]
    )
    assert sorted(constraints["required_place_ids"]) == sorted(
        [places["topkapi"], places["archaeology"]]
    )


def test_a_required_place_can_be_removed_and_the_other_constraints_stay(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    body = ok(remove_visit(client, route.id, places["archaeology"], 1, as_elena))

    assert visits(body)[1] == [places["spice_bazaar"]]
    assert_day_plan(body, minutes, keys)
    # The museums were the only visit with an unknown fee, so the total is complete now.
    assert warnings_by_place(body) == {
        places["hagia_sophia"]: {"PRAYER_TIMES"},
        places["hammam"]: {"FEE_SYNTHETIC"},
    }
    assert route_warnings(body) == set()
    constraints = stored_constraints(db_session, route.id)
    constraints["removed_place_ids"].sort()
    assert constraints == {
        "category_weights": {"museum": 2},
        "max_walking_minutes": WALKING_LIMIT,
        "required_place_ids": [places["topkapi"]],
        "removed_place_ids": sorted([places["grand_bazaar"], places["archaeology"]]),
    }


def test_the_only_visit_of_a_day_cannot_be_removed(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """Day 3 has Galata Tower and its two meal breaks; meal breaks do not count (UC-06 A4)."""
    before = snapshot(db_session, route.id)

    response = remove_visit(client, route.id, places["galata"], 1, as_elena)

    assert_field_error(response, ["path", "place_id"], "last_visit_of_day")
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("place", ["pera", "grand_bazaar", "unknown"])
def test_a_place_that_is_not_in_the_route_gets_422(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
) -> None:
    before = snapshot(db_session, route.id)
    place_id = places.get(place, 999_999_999)

    response = remove_visit(client, route.id, place_id, 1, as_elena)

    assert_field_error(response, ["path", "place_id"], "place_not_in_route")
    assert snapshot(db_session, route.id) == before
