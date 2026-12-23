"""Acceptance tests: the two @FR-41 scenarios of tests/acceptance/features/validation.feature
(CR-17, #254; WBS-5.3d, #52).

Each test is its scenario through the API: Elena adds the place by hand, then sends "More museums",
an edit that calls the route LLM (Q-82, Q-97). The LLM is scripted; travel times are straight-line
estimates. "She sees ..." is the route's warning with the place's name in `places`; the page's text
is tested in tests/unit/frontend/requiredPlaceWarnings.test.tsx.
"""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    offline,
    route_from_prompt,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import (
    DINNER,
    PLACES,
    PlaceSpec,
    add_spec,
    add_visit,
    bearer,
    ok,
    visits,
)
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit
from tests.unit.backend.edit_cases import changes, weight

from app.models import Route, User

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
TUESDAY = date(2026, 12, 29)
KEYS = ("topkapi", "hagia_sophia", "archaeology", "pera", "istanbul_modern", "galata")
MUSEUM_B = PlaceSpec("Müze B", "Museum B", "museum", 41.0100, 28.9790)


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """No ORS key: the scenarios never call OpenRouteService."""
    return offline(api_settings)


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(NOW)


@pytest.fixture
def app(api_app: FastAPI, db_session: Session) -> FastAPI:
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return {key: add_spec(db_session, PLACES[key]) for key in KEYS}


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> User:
    return make_user("elena@example.com")


@pytest.fixture
def headers(elena: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(elena.id))


@pytest.fixture
def her_route(db_session: Session, elena: User, places: dict[str, int]) -> Route:
    """Elena's 1-day trip on Tuesday 2026-12-29."""
    return store_route(
        db_session,
        elena,
        [
            [
                visit(places["hagia_sophia"], "0.00"),
                visit(places["galata"], "1000.00"),
                LUNCH,
                DINNER,
            ]
        ],
        start_date=TUESDAY,
        interests=("museum", "place_of_worship", "viewpoint"),
    )


def add_by_hand(
    client: TestClient, route: Route, place_id: int, headers: dict[str, str]
) -> dict[str, Any]:
    """The route after Elena added the place to day 1; the place is in its timeline."""
    body = ok(add_visit(client, route.id, place_id, 1, route.version, headers))
    assert place_id in visits(body)[0]
    return body


def ask_for_more_museums(
    app: FastAPI, client: TestClient, route: dict[str, Any], headers: dict[str, str]
) -> dict[str, Any]:
    """The answer to "More museums", with a route the LLM planned from the prompt's candidates."""
    llm = ScriptedLLM(json.dumps(changes(weight("museum", "more"))), route_from_prompt())
    use_llm(app, llm)
    body = ok(
        client.post(
            f"/api/v1/routes/{route['id']}/text-edits",
            json={"version": route["version"], "text": "More museums"},
            headers=headers,
        )
    )
    assert body["status"] == "applied"
    assert len(llm.calls) == 2  # the edit was understood, then the route LLM planned the day
    return body["route"]


def named_warnings(route: dict[str, Any]) -> list[tuple[str, str]]:
    """The route's warnings that name a place: (code, English name)."""
    return [
        (w["code"], route["places"][str(w["place_id"])]["name_en"])
        for w in route["route"]["warnings"]
        if w.get("place_id") is not None
    ]


def required(db: Session, route: Route) -> list[int]:
    db.refresh(route)
    return route.constraints["required_place_ids"]


def test_SC01_a_required_place_that_is_closed_on_every_trip_day_is_reported(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    her_route: Route,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    # Given Elena added Topkapı Palace by hand to her 1-day trip on Tuesday 2026-12-29
    topkapi = places["topkapi"]
    db_session.execute(
        text("DELETE FROM place_opening_hours WHERE place_id = :id AND weekday = 1"),
        {"id": topkapi},  # closed on Tuesdays
    )
    route = add_by_hand(api_client, her_route, topkapi, headers)

    # When she sends the edit request "More museums"
    edited = ask_for_more_museums(app, api_client, route, headers)

    # Then Topkapı Palace is not in the timeline
    assert topkapi not in visits(edited)[0]
    # And it is still one of her required places
    assert topkapi in required(db_session, her_route)
    # And she sees "Topkapı Palace is closed on every day of your trip"
    assert named_warnings(edited) == [("REQUIRED_PLACE_CLOSED", "Topkapı Palace")]


def test_SC01_a_required_place_that_is_no_longer_active_is_reported_not_planned(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    her_route: Route,
    headers: dict[str, str],
) -> None:
    # Given Elena added "Museum B" to her route by hand
    museum_b = add_spec(db_session, MUSEUM_B)
    route = add_by_hand(api_client, her_route, museum_b, headers)
    # And "Museum B" has been deactivated since then
    db_session.execute(text("UPDATE places SET is_active = false WHERE id = :id"), {"id": museum_b})

    # When she sends the edit request "More museums"
    edited = ask_for_more_museums(app, api_client, route, headers)

    # Then "Museum B" is not in the timeline
    assert museum_b not in visits(edited)[0]
    # And it is still one of her required places
    assert museum_b in required(db_session, her_route)
    # And she is told that "Museum B" is currently not available
    assert named_warnings(edited) == [("REQUIRED_PLACE_INACTIVE", "Museum B")]
