"""Acceptance tests: the @FR-37 dish scenarios of tests/acceptance/features/route_view.feature.

Covered here (CR-06, #178, R18): the API steps. A route is stored as generation stores it and
opened or edited through the API; each meal break carries a dish from the team's list
(`app.meals.dishes`). Covered in `tests/unit/frontend/mealDishes.test.tsx`: the screen text
("Local dish: …") and "The dish is shown in the chosen language".
"""

from collections.abc import Callable
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import FakeOrs, ors_client
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

from app.api.deps import get_ors_client
from app.meals.dishes import DISHES

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
BY_CODE = {dish.code: dish for dish in DISHES}
# Meal breaks with the mid-range estimates as their costs (BR-11).
LUNCH: dict[str, Any] = {"kind": "meal", "label": "Lunch", "cost_try": Decimal("800.00")}
DINNER: dict[str, Any] = {"kind": "meal", "label": "Dinner", "cost_try": Decimal("1200.00")}
TOPKAPI = (41.0115, 28.9834)  # Historic Peninsula
GALATA = (41.0256, 28.9741)  # Beyoğlu-Galata


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id)}"}


def place(db: Session, name: str, point: tuple[float, float]) -> int:
    lat, lon = point
    return add_place(db, name, lat=lat, lon=lon)


def two_days(db: Session, user: Any, level: str = "mid_range") -> Any:
    """Two days, each with a visit, lunch, a visit and dinner."""
    first, second = place(db, "Topkapı Sarayı", TOPKAPI), place(db, "Galata Kulesi", GALATA)
    third, fourth = place(db, "Ayasofya", (41.0086, 28.9802)), place(db, "Pera", (41.0317, 28.9754))
    route = store_route(
        db,
        user,
        [
            [visit(first), LUNCH, visit(second), DINNER],
            [visit(third), LUNCH, visit(fourth), DINNER],
        ],
    )
    if level != "mid_range":
        db.execute(
            text("UPDATE routes SET budget_level = :l WHERE id = :id"), {"l": level, "id": route.id}
        )
        db.expire(route)
    return route


def meals(body: dict[str, Any]) -> list[list[dict[str, Any]]]:
    return [[s for s in day["stops"] if s["kind"] == "meal"] for day in body["route"]["days"]]


@pytest.mark.parametrize("level", ["economy", "mid_range", "high"])
def test_SC01_every_meal_break_suggests_a_local_dish_of_the_budget_level(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str], level: str
) -> None:
    # Given Elena's 2-day route at the "<level>" level has a lunch and a dinner break on each day
    route = two_days(db_session, elena, level)

    # When she opens the route
    body = api_client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()

    # Then every lunch and dinner break shows a dish from the team's list for the "<level>" level
    assert body["trip"]["budget_level"] == level
    breaks = [stop for day in meals(body) for stop in day]
    assert len(breaks) == 4
    for stop in breaks:
        dish = BY_CODE[stop["suggestion"]["code"]]
        assert level in dish.levels
        assert stop["label"] in dish.meals


def test_SC01_a_suggestion_names_a_dish_of_the_area_never_a_restaurant_or_a_price(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    # Given day 1 of Elena's route at the "mid_range" level has lunch right after Topkapı Palace
    route = two_days(db_session, elena)

    # When she opens day 1
    body = api_client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()

    # Then the lunch break shows "fish sandwich" (the screen adds "Local dish: ")
    lunch = meals(body)[0][0]
    assert lunch["suggestion"] == {
        "code": "balik_ekmek",
        "name": "balık ekmek",
        "name_en": "fish sandwich",
    }
    assert "Historic Peninsula" in BY_CODE["balik_ekmek"].areas
    # And the lunch break still costs the mid-range lunch estimate
    assert lunch["cost_try"] == "800.00"
    assert lunch["place_id"] is None


def test_SC01_the_same_meal_does_not_get_the_same_dish_on_two_days_in_a_row(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    # Given Elena's 3-day route visits the Historic Peninsula on every day
    sights = [place(db_session, f"Sight {n}", (41.0086 + 0.001 * n, 28.9802)) for n in range(6)]
    route = store_route(
        db_session,
        elena,
        [[visit(sights[2 * d]), LUNCH, visit(sights[2 * d + 1]), DINNER] for d in range(3)],
    )

    # When she opens the route
    body = api_client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()

    # Then no lunch and no dinner has the dish of the same meal of the day before
    codes = [[stop["suggestion"]["code"] for stop in day] for day in meals(body)]
    for before, after in pairwise(codes):
        assert before[0] != after[0]
        assert before[1] != after[1]


def test_SC01_after_an_edit_every_day_still_has_one_lunch_and_one_dinner_each_with_a_dish(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
) -> None:
    api_app.dependency_overrides[get_ors_client] = lambda: ors_client(FakeOrs())  # no network
    # Given Elena's 2-day route has a lunch and a dinner break on each day
    route = two_days(db_session, elena)
    opened = api_client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()
    second = meals(opened)[0][0]  # day 1: the visit after lunch is position 3
    moving = opened["route"]["days"][0]["stops"][second["position"]]["place_id"]

    # When she moves a visit
    response = api_client.post(
        f"{ROUTES}/{route.id}/visits/{moving}/move",
        json={"version": opened["version"], "direction": "up"},
        headers=as_elena,
    )

    # Then every day still has exactly one lunch break and one dinner break
    assert response.status_code == 200
    for body in (response.json(), api_client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()):
        for day in meals(body):
            assert sorted(stop["label"] for stop in day) == ["Dinner", "Lunch"]
            # And each of them shows a dish
            for stop in day:
                assert stop["suggestion"]["code"] in BY_CODE
