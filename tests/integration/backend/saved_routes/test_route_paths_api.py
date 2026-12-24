"""CR-20: `GET /api/v1/routes/{route_id}/paths` with a real login and database; ORS is a fake.

The way of the walking and driving legs of one day along the streets, for the map. Another user's
route gets the same 404 as an unknown one (FR-15), and the stored route never changes.
"""

import logging
import uuid
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.route_engine.distance import Coordinate, OrsUnavailableError
from app.route_paths.service import PathLookup, get_directions_client, get_path_lookup

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
STAY = ("Hotel in Sultanahmet", 41.00541, 28.97681)


class FakeDirections:
    timeout = 5.0

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.calls: list[tuple[list[tuple[float, float]], str]] = []

    def shapes(
        self, points: Sequence[Coordinate], mode: str, *, timeout: float
    ) -> list[list[tuple[float, float]]]:
        self.calls.append(([(p.lat, p.lon) for p in points], mode))
        if self.error:
            raise self.error
        return [[(41.01, 28.99)] for _ in points[:-1]]


def leg(place_id: int, mode: str) -> dict[str, Any]:
    return {**visit(place_id), "travel_minutes_from_previous": 10, "travel_mode": mode}


def url(route_id: uuid.UUID | str, query: str = "version=1&day=1") -> str:
    return f"{ROUTES}/{route_id}/paths?{query}"


@pytest.fixture
def fake() -> FakeDirections:
    return FakeDirections()


@pytest.fixture
def client(api_app: Any, fake: FakeDirections) -> Iterator[TestClient]:
    lookup = PathLookup()
    api_app.dependency_overrides[get_directions_client] = lambda: fake
    api_app.dependency_overrides[get_path_lookup] = lambda: lookup
    with TestClient(api_app) as client:
        yield client


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id)}"}


@pytest.fixture
def places(db_session: Session) -> list[int]:
    return [
        add_place(db_session, "Ayasofya", lat=41.00862, lon=28.97802),
        add_place(db_session, "Galata Kulesi", lat=41.02567, lon=28.97412),
        add_place(db_session, "Pera Müzesi", lat=41.03215, lon=28.98375),
    ]


def test_a_day_gets_the_ways_of_its_walks_and_drives(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
) -> None:
    a, b, c = places
    route = store_route(
        db_session,
        elena,
        [[leg(a, "walking"), LUNCH, leg(b, "driving")], [leg(c, "walking")]],
        accommodation=STAY,
    )

    response = client.get(url(route.id), headers=as_elena)

    assert response.status_code == 200
    assert response.json() == {
        "version": 1,
        "day_number": 1,
        "legs": [
            {
                "to_position": 1,
                "path": [[41.00541, 28.97681], [41.01, 28.99], [41.00862, 28.97802]],
            },
            {
                "to_position": 3,
                "path": [[41.00862, 28.97802], [41.01, 28.99], [41.02567, 28.97412]],
            },
        ],
    }
    assert response.headers["Cache-Control"] == "private, no-store"
    # Only the day asked for; the second time from memory.
    assert [mode for _, mode in fake.calls] == ["walking", "driving"]
    assert client.get(url(route.id), headers=as_elena).json() == response.json()
    assert len(fake.calls) == 2


def test_an_estimated_leg_stays_straight(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places[0]), leg(places[1], "walking")]],
        warnings=[{"code": "TRAVEL_ESTIMATED", "day": 1, "position": 2}],
    )

    response = client.get(url(route.id), headers=as_elena)

    assert (response.status_code, response.json()["legs"]) == (200, [])
    assert fake.calls == []


def test_a_transit_trip_asks_only_for_its_walks(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places[0]), leg(places[1], "driving"), leg(places[2], "walking")]],
        constraints={"transport_mode": "transit"},
    )

    response = client.get(url(route.id), headers=as_elena)

    assert [found["to_position"] for found in response.json()["legs"]] == [3]
    assert [mode for _, mode in fake.calls] == ["walking"]


def test_a_failing_service_is_not_an_error_and_no_position_is_logged(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    fake.error = OrsUnavailableError("timeout")
    route = store_route(db_session, elena, [[leg(places[0], "walking")]], accommodation=STAY)

    response = client.get(url(route.id), headers=as_elena)

    assert response.status_code == 200
    assert response.json() == {"version": 1, "day_number": 1, "legs": []}
    assert "41.0054" not in caplog.text
    assert "28.9768" not in caplog.text


def test_without_a_key_the_legs_stay_straight(
    api_app: Any,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
) -> None:
    # The real dependency: the test settings have no ORS key.
    route = store_route(db_session, elena, [[visit(places[0]), leg(places[1], "walking")]])

    with TestClient(api_app) as client:
        response = client.get(url(route.id), headers=as_elena)

    assert (response.status_code, response.json()["legs"]) == (200, [])


def test_another_users_route_is_like_an_unknown_one(
    client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
) -> None:
    other = store_route(
        db_session,
        make_user("other@example.com"),
        [[visit(places[0]), leg(places[1], "walking")]],
    )

    for route_id in (other.id, uuid.uuid4()):
        response = client.get(url(route_id), headers=as_elena)
        assert (response.status_code, response.json()) == (404, {"detail": "Route not found"})
    assert fake.calls == []


def test_another_version_is_a_conflict(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
    fake: FakeDirections,
) -> None:
    route = store_route(db_session, elena, [[visit(places[0]), leg(places[1], "walking")]])

    response = client.get(url(route.id, "version=2&day=1"), headers=as_elena)

    assert response.status_code == 409
    assert fake.calls == []


@pytest.mark.parametrize("query", ["version=1", "day=1", "version=1&day=0", "version=0&day=1"])
def test_the_version_and_the_day_are_needed(
    client: TestClient, as_elena: dict[str, str], query: str
) -> None:
    assert client.get(url(uuid.uuid4(), query), headers=as_elena).status_code == 422


def test_a_login_is_required(client: TestClient) -> None:
    assert client.get(url(uuid.uuid4())).status_code == 401


def test_a_day_the_route_does_not_have_has_no_legs(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
) -> None:
    route = store_route(db_session, elena, [[visit(places[0])]])

    response = client.get(url(route.id, "version=1&day=5"), headers=as_elena)

    assert (response.status_code, response.json()["legs"]) == (200, [])


def test_the_stored_route_does_not_change(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: list[int],
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places[0]), leg(places[1], "driving")]],
        updated_at=datetime.now(UTC).replace(microsecond=0) - timedelta(days=3),
    )
    before = client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()

    client.get(url(route.id), headers=as_elena)

    assert client.get(f"{ROUTES}/{route.id}", headers=as_elena).json() == before
    assert db_session.scalar(text("SELECT count(*) FROM travel_times")) == 0
