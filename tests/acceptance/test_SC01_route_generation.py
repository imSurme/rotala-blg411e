"""Acceptance tests: the @SC-01 scenarios of tests/acceptance/features/route_generation.feature
that need the generation endpoint (WBS-4.4 B1, #108). The LLM is always scripted.

"Candidates match the chosen interests" is Deniz's (tests/integration/backend/test_candidates.py).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    candidate_ids,
    offline,
    route_from_prompt,
    share_sessions,
    use_llm,
)

from app.models import Route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
ELENAS_TRIP: dict[str, Any] = {
    "start_date": "2026-12-26",
    "day_count": 3,
    "budget_try": "15000.00",
    "budget_level": "mid_range",
    "pace": "relaxed",
    "visitor_type": "foreign",
    "interests": ["museum", "palace"],
    "accommodation": {"lat": 41.0055, "lon": 28.9768, "name": "Hotel in Sultanahmet"},
}


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """No ORS key: the scenarios never call OpenRouteService."""
    return offline(api_settings)


@pytest.fixture
def elena(
    api_app: FastAPI,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> tuple[Any, dict[str, str]]:
    """Background: Elena is logged in; today is 18 December 2026."""
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))
    share_sessions(api_app, db_session)
    user = make_user("elena@example.com")
    return user, {"Authorization": f"Bearer {issue_token(user.id)}"}


def visits(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for d in body["route"]["days"] for s in d["stops"] if s["kind"] == "visit"]


def test_SC01_elena_gets_a_3_day_route_made_only_of_database_places(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    make_place: Callable[..., int],
    elena: tuple[Any, dict[str, str]],
) -> None:
    user, headers = elena
    places = [make_place(f"Museum {n}", "museum") for n in range(5)]
    places += [make_place(f"Palace {n}", "palace") for n in range(3)]
    llm = ScriptedLLM(route_from_prompt(per_day=2))
    use_llm(api_app, llm)

    response = api_client.post(ROUTES, json=ELENAS_TRIP, headers=headers)

    assert response.status_code == 201
    body = response.json()
    assert len(body["route"]["days"]) == 3
    [(_, messages)] = llm.calls
    stops = visits(body)
    assert {stop["place_id"] for stop in stops} <= set(candidate_ids(messages)) <= set(places)
    assert len({stop["place_id"] for stop in stops}) == len(stops)
    assert all(0 < len(stop["explanation"]) <= 200 for stop in stops)
    route = db_session.scalars(select(Route).where(Route.user_id == user.id)).one()
    assert (route.status, str(route.id)) == ("draft", body["id"])


def test_SC01_fewer_matching_places_than_trip_days_give_no_route(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    make_place: Callable[..., int],
    elena: tuple[Any, dict[str, str]],
) -> None:
    user, headers = elena
    make_place("Market 1", "market")
    make_place("Market 2", "market")
    llm = ScriptedLLM(route_from_prompt())
    use_llm(api_app, llm)

    response = api_client.post(
        ROUTES, json={**ELENAS_TRIP, "interests": ["market"]}, headers=headers
    )

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["loc"] == ["body", "interests"]
    assert "Choose more interests or fewer days" in error["msg"]
    assert llm.calls == []
    count = select(func.count()).select_from(Route).where(Route.user_id == user.id)
    assert db_session.scalar(count) == 0


def test_SC01_an_llm_day_with_more_than_13_visits_is_not_accepted(
    api_app: FastAPI,
    api_client: TestClient,
    make_place: Callable[..., int],
    elena: tuple[Any, dict[str, str]],
) -> None:
    _, headers = elena
    places = [make_place(f"Museum {n}", "museum", visit_minutes=15) for n in range(16)]
    llm = ScriptedLLM(answer(places[:14], places[14:15], places[15:]), route_from_prompt(1))
    use_llm(api_app, llm)

    response = api_client.post(ROUTES, json=ELENAS_TRIP, headers=headers)

    assert response.status_code == 201
    assert len(llm.calls) == 2
    retry = llm.calls[1][1]
    assert retry[-1]["role"] == "user"
    assert "not valid" in retry[-1]["content"]
    assert "13" in retry[-1]["content"]  # the error names the limit
    for day in response.json()["route"]["days"]:
        assert sum(stop["kind"] == "visit" for stop in day["stops"]) <= 13
