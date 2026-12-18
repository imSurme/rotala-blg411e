"""A local dish on every meal break of a stored route (CR-06, issue #178, R18; FR-37).

The dish is chosen when the route is read: opening the route and the answer of a manual edit both
carry one on each lunch and dinner break, no dish is suggested on two days in a row, and nothing
about it is stored.
"""

from itertools import pairwise
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import move_visit, ok

from app.meals.dishes import DISHES
from app.models import Route

pytestmark = pytest.mark.integration

LEVEL = "mid_range"  # store_route's budget level


def meals(body: dict[str, Any]) -> list[dict[str, dict[str, Any]]]:
    """Each day's lunch and dinner breaks by label."""
    return [
        {stop["label"]: stop for stop in day["stops"] if stop["kind"] == "meal"}
        for day in body["route"]["days"]
    ]


def assert_dishes(body: dict[str, Any]) -> None:
    by_code = {dish.code: dish for dish in DISHES}
    days = meals(body)
    for day in days:
        assert set(day) == {"Lunch", "Dinner"}
        for label, stop in day.items():
            suggestion = stop["suggestion"]
            dish = by_code[suggestion["code"]]
            assert (suggestion["name"], suggestion["name_en"]) == (dish.name, dish.name_en)
            assert label in dish.meals
            assert LEVEL in dish.levels
    for before, after in pairwise(days):
        yesterday = {stop["suggestion"]["code"] for stop in before.values()}
        assert not yesterday & {stop["suggestion"]["code"] for stop in after.values()}
    for day in body["route"]["days"]:
        for stop in day["stops"]:
            if stop["kind"] == "visit":
                assert stop["suggestion"] is None


def test_an_opened_route_has_a_dish_on_every_meal_break(
    client: TestClient, route: Route, as_elena: dict[str, str]
) -> None:
    body = ok(client.get(f"/api/v1/routes/{route.id}", headers=as_elena))

    assert_dishes(body)
    # Day 1's lunch follows Topkapı Palace, in the Historic Peninsula.
    assert meals(body)[0]["Lunch"]["suggestion"]["code"] == "balik_ekmek"


def test_after_a_manual_edit_every_break_still_has_a_dish_and_none_is_stored(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert_dishes(body)
    assert_dishes(ok(client.get(f"/api/v1/routes/{route.id}", headers=as_elena)))
    columns = db_session.scalars(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = 'route_stops'")
    ).all()
    assert not [c for c in columns if "suggest" in c or "dish" in c]
