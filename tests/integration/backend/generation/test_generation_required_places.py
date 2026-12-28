"""Places the traveler puts into a new trip, e.g. favorites (CR-19; FR-23, FR-41)."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    insert_place,
    insert_places,
    prompt_data,
    rate_limited,
    route_from_prompt,
    share_sessions,
    use_llm,
)

from app.models import Route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
TRIP: dict[str, Any] = {
    "start_date": "2026-12-26",  # a Saturday
    "day_count": 2,
    "budget_try": "15000.00",
    "budget_level": "mid_range",
    "pace": "relaxed",
    "interests": ["museum"],
}


@pytest.fixture
def app(api_app: FastAPI, db_session: Session, set_clock: Callable[[datetime], None]) -> FastAPI:
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def plan(
    app: FastAPI, api_client: TestClient, make_user: Any, issue_token: Any
) -> Callable[..., Any]:
    user = make_user("elena@example.com")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}

    def send(required: list[Any], **changes: Any) -> Any:
        return api_client.post(
            ROUTES, json={**TRIP, **changes, "required_place_ids": required}, headers=headers
        )

    return send


def visited(body: dict[str, Any]) -> set[int]:
    return {
        stop["place_id"]
        for day in body["route"]["days"]
        for stop in day["stops"]
        if stop["kind"] == "visit"
    }


def left_out(body: dict[str, Any]) -> dict[int, str]:
    return {
        warning["place_id"]: warning["code"]
        for warning in body["route"]["warnings"]
        if warning["code"].startswith("REQUIRED_PLACE_")
    }


def ignoring(*place_ids: int) -> Callable[[list[dict[str, str]]], str]:
    """An LLM answer that leaves the given places out although it was told to keep them."""

    def build(messages: list[dict[str, str]]) -> str:
        data = prompt_data(messages)
        ids = [c["id"] for c in data["candidates"] if c["id"] not in place_ids]
        return json.dumps(
            {
                "days": [
                    {"day_number": n, "stops": [{"place_id": ids[n], "explanation": "Yes."}]}
                    for n in (1, 2)
                ]
            }
        )

    return build


def test_a_required_place_outside_the_interests_is_planned_and_stays_required(
    app: FastAPI, plan: Callable[..., Any], db_session: Session
) -> None:
    insert_places(db_session, 6, "museum")
    market = insert_place(db_session, "Kapalıçarşı", "market")
    llm = ScriptedLLM(ignoring(market))
    use_llm(app, llm)

    response = plan([market])

    assert response.status_code == 201, response.text
    assert market in visited(response.json())
    assert left_out(response.json()) == {}
    route = db_session.get(Route, uuid.UUID(response.json()["id"]))
    assert route is not None
    assert route.constraints["required_place_ids"] == [market]


def test_the_prompt_names_the_required_places(
    app: FastAPI, plan: Callable[..., Any], db_session: Session
) -> None:
    insert_places(db_session, 6, "museum")
    market = insert_place(db_session, "Kapalıçarşı", "market")
    seen: list[dict[str, Any]] = []

    def answer(messages: list[dict[str, str]]) -> str:
        seen.append(prompt_data(messages))
        return route_from_prompt(per_day=2)(messages)

    use_llm(app, ScriptedLLM(answer))

    assert plan([market]).status_code == 201
    assert seen[0]["trip"]["required_ids"] == [market]


def test_without_an_llm_answer_rotalas_own_route_keeps_them(
    app: FastAPI, plan: Callable[..., Any], db_session: Session
) -> None:
    insert_places(db_session, 6, "museum")
    market = insert_place(db_session, "Kapalıçarşı", "market")
    use_llm(app, ScriptedLLM(*[rate_limited("any")] * 10))

    response = plan([market])

    assert response.status_code == 201, response.text
    assert market in visited(response.json())


def test_a_place_that_cannot_be_planned_is_named_with_the_reason(
    app: FastAPI, plan: Callable[..., Any], db_session: Session
) -> None:
    insert_places(db_session, 6, "museum")
    inactive = insert_place(db_session, "Kapanan Müze", "museum")
    db_session.execute(text("UPDATE places SET is_active = false WHERE id = :i"), {"i": inactive})
    mondays = insert_place(db_session, "Pazartesi Müzesi", "museum")
    db_session.execute(text("UPDATE places SET hours_status = 'osm' WHERE id = :i"), {"i": mondays})
    db_session.execute(
        text(
            "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
            " VALUES (:i, 1, 540, 1020)"
        ),
        {"i": mondays},
    )
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=2)))

    response = plan([inactive, mondays])

    assert response.status_code == 201, response.text
    assert left_out(response.json()) == {
        inactive: "REQUIRED_PLACE_INACTIVE",
        mondays: "REQUIRED_PLACE_CLOSED",
    }
    assert not {inactive, mondays} & visited(response.json())


def test_ten_long_visits_on_one_day_still_give_a_route(
    app: FastAPI, plan: Callable[..., Any], db_session: Session
) -> None:
    places = insert_places(db_session, 10, "museum", visit_minutes=120)
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=5)))

    response = plan(places, day_count=1)

    assert response.status_code == 201, response.text
    assert visited(response.json()) == set(places)


@pytest.mark.parametrize("count", [1, 2, 9, 10])
def test_up_to_10_required_places_are_planned(
    app: FastAPI, plan: Callable[..., Any], db_session: Session, count: int
) -> None:
    """FR-79: the points next to both limits; 11 places get 422 (next test)."""
    places = insert_places(db_session, max(count, 2), "museum")[:count]
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=5)))

    response = plan(places)

    assert response.status_code == 201, response.text
    assert visited(response.json()) >= set(places)
    assert left_out(response.json()) == {}


@pytest.mark.parametrize(
    ("required", "problem"),
    [
        ([999_999_999], "place_not_found"),
        (list(range(1, 12)), "too_long"),
        (["x"], "int_type"),
        ([0], "greater_than_equal"),
    ],
)
def test_wrong_places_get_422_without_an_llm_call(
    app: FastAPI,
    plan: Callable[..., Any],
    db_session: Session,
    required: list[Any],
    problem: str,
) -> None:
    insert_places(db_session, 6, "museum")
    llm = ScriptedLLM(route_from_prompt(per_day=2))
    use_llm(app, llm)

    response = plan(required)

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert (error["type"], error["loc"][:2]) == (problem, ["body", "required_place_ids"])
    assert llm.models == []
