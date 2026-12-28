"""Adding a found place to a day, `POST /api/v1/routes/{id}/visits` (WBS-7.1, #73).

FR-52, FR-53, BR-01, BR-04, BR-06 and FR-65: the place is visited once, on the chosen day, at its
current fee; it becomes a required place and is no longer a removed one; the other visits keep
their order. A day holds at most 13 visits (15 stops with its two meal breaks). The place goes
last in its day (Q-67) and has no explanation and no warning for that (Q-68), as the PO decided
on 5 Dec.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    add_filler,
    add_visit,
    assert_day_plan,
    assert_field_error,
    assert_totals,
    ok,
    search_places,
    snapshot,
    stop_of,
    store_one_day_route,
    stored_constraints,
    visits,
    warnings_by_place,
)

from app.models import Route

pytestmark = pytest.mark.integration


def test_an_added_place_is_on_the_chosen_day_once_at_its_current_fee(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
) -> None:
    p = places

    body = ok(add_visit(client, route.id, p["pera"], 2, 1, as_elena))

    assert body["version"] == 2
    days = visits(body)
    assert days[0] == [p["topkapi"], p["hagia_sophia"], p["hammam"]]
    assert days[1].count(p["pera"]) == 1
    assert [place for place in days[1] if place != p["pera"]] == [
        p["archaeology"],
        p["spice_bazaar"],
    ]
    assert days[2] == [p["galata"]]
    day, pera = stop_of(body, p["pera"])
    assert (day, pera["cost_try"]) == (2, "600.00")  # the fee for a foreign visitor (BR-01)
    assert body["places"][str(p["pera"])]["name"] == "Pera Müzesi"
    assert_day_plan(body, minutes, keys)
    assert_totals(body)
    constraints = stored_constraints(db_session, route.id)
    assert sorted(constraints["required_place_ids"]) == sorted(
        [p["topkapi"], p["archaeology"], p["pera"]]
    )
    assert constraints["removed_place_ids"] == [p["grand_bazaar"]]


def test_adding_a_removed_place_takes_it_out_of_the_removed_places(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    body = ok(add_visit(client, route.id, places["grand_bazaar"], 3, 1, as_elena))

    assert places["grand_bazaar"] in visits(body)[2]
    constraints = stored_constraints(db_session, route.id)
    assert constraints["removed_place_ids"] == []
    assert sorted(constraints["required_place_ids"]) == sorted(
        [places["topkapi"], places["archaeology"], places["grand_bazaar"]]
    )


def test_an_added_place_is_the_last_visit_of_its_day(
    client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    body = ok(add_visit(client, route.id, places["pera"], 2, 1, as_elena))

    assert visits(body)[1] == [places["archaeology"], places["spice_bazaar"], places["pera"]]


def test_a_place_added_by_hand_has_no_explanation_and_no_warning_for_it(
    client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """Pera's hours and fee are known, so any warning on its visit would be the FR-42 one."""
    body = ok(add_visit(client, route.id, places["pera"], 2, 1, as_elena))

    assert stop_of(body, places["pera"])[1]["explanation"] is None
    assert places["pera"] not in warnings_by_place(body)


def test_a_13th_visit_is_accepted_and_a_14th_gets_422(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
) -> None:
    """BR-04: 15 stops a day, two of them the meal breaks."""
    fillers = [add_filler(db_session, number) for number in range(1, 15)]
    day = store_one_day_route(db_session, elena, fillers[:12])

    thirteenth = ok(add_visit(client, day.id, fillers[12], 1, 1, as_elena))
    before = snapshot(db_session, day.id)
    fourteenth = add_visit(client, day.id, fillers[13], 1, 2, as_elena)

    assert len(visits(thirteenth)[0]) == 13
    assert len(thirteenth["route"]["days"][0]["stops"]) == 15
    assert_field_error(fourteenth, ["body", "day"], "day_full")
    assert snapshot(db_session, day.id) == before


def test_a_12th_visit_is_accepted(
    client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    """BR-04: the point next to the limit of 13."""
    fillers = [add_filler(db_session, number) for number in range(1, 13)]
    day = store_one_day_route(db_session, elena, fillers[:11])

    twelfth = ok(add_visit(client, day.id, fillers[11], 1, 1, as_elena))

    assert len(visits(twelfth)[0]) == 12


@pytest.mark.parametrize("day", [1, 2, 3])
def test_a_place_can_be_added_to_every_day(
    client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str], day: int
) -> None:
    """FR-52: the first and the last day of the trip too; days 0 and 4 get 422 below."""
    body = ok(add_visit(client, route.id, places["pera"], day, 1, as_elena))

    assert [places["pera"] in visited for visited in visits(body)] == [d == day for d in (1, 2, 3)]


@pytest.mark.parametrize(
    ("place", "day", "error_type"),
    [
        ("unknown", 2, "place_not_found"),
        ("rahmi_koc", 2, "place_not_found"),  # inactive (FR-65)
        ("topkapi", 2, "place_already_in_route"),  # visited on day 1 (BR-04)
        ("archaeology", 2, "place_already_in_route"),
    ],
)
def test_an_unknown_inactive_or_visited_place_gets_422(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    place: str,
    day: int,
    error_type: str,
) -> None:
    before = snapshot(db_session, route.id)

    response = add_visit(client, route.id, places.get(place, 999_999_999), day, 1, as_elena)

    assert_field_error(response, ["body", "place_id"], error_type)
    assert snapshot(db_session, route.id) == before


def test_a_place_deactivated_after_the_search_gets_422(
    client: TestClient,
    api_client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    found = ok(search_places(api_client, as_elena, route_id=str(route.id), q="pera"))["places"]
    assert [place["id"] for place in found] == [places["pera"]]
    db_session.execute(
        text("UPDATE places SET is_active = false WHERE id = :id"), {"id": places["pera"]}
    )
    before = snapshot(db_session, route.id)

    response = add_visit(client, route.id, places["pera"], 2, 1, as_elena)

    assert_field_error(response, ["body", "place_id"], "place_not_found")
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("day", [0, 4])
def test_a_day_outside_the_trip_gets_422(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    day: int,
) -> None:
    before = snapshot(db_session, route.id)

    response = add_visit(client, route.id, places["pera"], day, 1, as_elena)

    assert_field_error(response, ["body", "day"], "day_out_of_range")
    assert snapshot(db_session, route.id) == before
