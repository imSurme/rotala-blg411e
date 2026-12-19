"""Acceptance tests: the @SC-11 scenarios of tests/acceptance/features/optional_extensions.feature.

Public transport suggestions next to the legs of a route (FR-69, CR-11, R17 #177), through
`GET /api/v1/routes/{route_id}/transit` with a fake Google Routes source. Covered here: the API's
answer for each scenario. The page steps (the route shown before the suggestions, the line under
the leg, the path in the line's colour with "via Google", the notices' texts) are tested in
`tests/unit/frontend/transit.test.tsx`.
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.route_engine.distance import Coordinate
from app.schemas.transit import TransitLine, TransitSuggestion
from app.transit.client import TransitLimitError, TransitUnavailableError
from app.transit.service import (
    TransitCache,
    TransitCalls,
    get_transit_cache,
    get_transit_calls,
    get_transit_client,
)

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"

T1 = TransitLine(
    name="T1",
    vehicle="TRAM",
    color="#1f5faa",
    from_stop="Gülhane",
    to_stop="Karaköy",
    stop_count=3,
    minutes=11,
    path=[(41.01262, 28.981), (41.01696, 28.97582), (41.02218, 28.97636)],
)
BY_TRAM = TransitSuggestion(minutes=26, walking_minutes=9, distance_meters=3105, lines=[T1])


class FakeSource:
    """Google Routes as the scenario needs it; counts the requests it is sent."""

    def __init__(self, answer: TransitSuggestion | Exception | None = BY_TRAM) -> None:
        self.answer = answer
        self.calls = 0

    def transit(
        self,
        origin: Coordinate,
        destination: Coordinate,
        departure: datetime,
        *,
        timeout: float = 5.0,
    ) -> TransitSuggestion | None:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def client(api_app: Any, source: FakeSource) -> Iterator[TestClient]:
    # One cache for the test, as the app keeps one per process.
    cache = TransitCache()
    api_app.dependency_overrides[get_transit_client] = lambda: source
    api_app.dependency_overrides[get_transit_cache] = lambda: cache
    api_app.dependency_overrides[get_transit_calls] = TransitCalls
    with TestClient(api_app) as client:
        yield client


@pytest.fixture
def caner(make_user: Callable[..., Any], issue_token: Callable[..., str]) -> tuple[Any, dict]:
    user = make_user("caner@example.com")
    return user, {"Authorization": f"Bearer {issue_token(user.id)}"}


@pytest.fixture
def route_id(db_session: Session, caner: tuple[Any, dict]) -> Any:
    """Saturday 26 Dec: Hagia Sophia, lunch, then by car to Galata Tower."""
    hagia_sophia = add_place(
        db_session, "Ayasofya", name_en="Hagia Sophia", lat=41.00862, lon=28.97802
    )
    galata = add_place(
        db_session, "Galata Kulesi", name_en="Galata Tower", lat=41.02567, lon=28.97412
    )
    driving = {**visit(galata), "travel_minutes_from_previous": 15, "travel_mode": "driving"}
    route = store_route(
        db_session,
        caner[0],
        [[visit(hagia_sophia), LUNCH, driving]],
        title="Caner's Saturday",
        warnings=[{"code": "FEE_UNKNOWN", "day": 1, "position": 3}],
    )
    return route.id


def opened(client: TestClient, route_id: Any, headers: dict) -> dict[str, Any]:
    response = client.get(f"{ROUTES}/{route_id}", headers=headers)
    assert response.status_code == 200
    return response.json()


def suggestions(client: TestClient, route_id: Any, headers: dict) -> dict[str, Any]:
    # The page sends the version it shows; a stored route starts at 1.
    response = client.get(f"{ROUTES}/{route_id}/transit?version=1", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_SC11_a_leg_gets_a_public_transport_suggestion_where_one_exists(
    client: TestClient, caner: tuple[Any, dict], route_id: Any
) -> None:
    # The route itself is a separate request: the page shows it before asking for these.
    assert opened(client, route_id, caner[1])["title"] == "Caner's Saturday"

    answer = suggestions(client, route_id, caner[1])

    assert answer["available"] is True
    [leg] = answer["legs"]
    assert (leg["day_number"], leg["to_position"], leg["status"]) == (1, 3, "suggested")
    assert leg["suggestion"]["minutes"] == 26
    [ride] = leg["suggestion"]["lines"]
    assert (ride["name"], ride["from_stop"], ride["to_stop"], ride["stop_count"]) == (
        "T1",
        "Gülhane",
        "Karaköy",
        3,
    )
    # The path for the map, in the line's colour.
    assert ride["color"] == "#1f5faa"
    assert ride["path"] == [list(point) for point in T1.path]


def test_SC11_suggestions_do_not_change_the_route(
    client: TestClient, caner: tuple[Any, dict], route_id: Any
) -> None:
    before = opened(client, route_id, caner[1])

    assert suggestions(client, route_id, caner[1])["legs"][0]["status"] == "suggested"

    after = opened(client, route_id, caner[1])
    assert after == before
    assert after["route"]["days"][0]["stops"][2]["travel_mode"] == "driving"
    assert after["route"]["warnings"] == [{"code": "FEE_UNKNOWN", "day": 1, "position": 3}]


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (TransitUnavailableError("timeout"), "unavailable"),
        (None, "no_transit"),
        # Google answers a transit request with only a walk when walking is best.
        (BY_TRAM.model_copy(update={"lines": []}), "walking_shorter"),
        (TransitLimitError("HTTP 429"), "limit_reached"),
    ],
    ids=[
        "does not answer",
        "finds no connection",
        "is not shorter than walking",
        "has reached its limit",
    ],
)
def test_SC11_a_leg_without_a_suggestion_says_why(
    client: TestClient,
    caner: tuple[Any, dict],
    route_id: Any,
    source: FakeSource,
    answer: TransitSuggestion | Exception | None,
    status: str,
) -> None:
    source.answer = answer
    before = opened(client, route_id, caner[1])

    [leg] = suggestions(client, route_id, caner[1])["legs"]

    assert leg["status"] == status
    assert leg["suggestion"] is None
    assert opened(client, route_id, caner[1]) == before


def test_SC11_public_transport_information_is_not_available(
    client: TestClient, caner: tuple[Any, dict], route_id: Any, source: FakeSource
) -> None:
    source.answer = TransitUnavailableError("HTTP 503")
    before = opened(client, route_id, caner[1])

    answer = suggestions(client, route_id, caner[1])

    # One message on the page instead of a notice per leg.
    assert answer["available"] is False
    assert opened(client, route_id, caner[1]) == before


def test_SC11_a_leg_asked_for_a_short_time_before_comes_from_the_cache(
    client: TestClient, caner: tuple[Any, dict], route_id: Any, source: FakeSource
) -> None:
    first = suggestions(client, route_id, caner[1])

    again = suggestions(client, route_id, caner[1])

    assert source.calls == 1
    assert again == first
