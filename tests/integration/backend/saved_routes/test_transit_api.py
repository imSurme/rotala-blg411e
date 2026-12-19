"""Transit suggestions for a stored route, with a real login and database (FR-69, R17 #177).

`GET /api/v1/routes/{route_id}/transit` answers for every leg between two visits; Google is a
fake here. Another user's route gets the same 404 as an unknown one (FR-15); Google failing or
missing never fails the request; reading changes neither `version` nor `updated_at`.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.models import User
from app.route_engine.distance import Coordinate
from app.schemas.transit import TransitLine, TransitSuggestion
from app.transit.client import TransitUnavailableError
from app.transit.service import (
    TransitCache,
    TransitCalls,
    get_transit_cache,
    get_transit_calls,
    get_transit_client,
)

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
ROUTE_NOT_FOUND = {"detail": "Route not found"}
ROUTE_CHANGED = {"detail": "This route was changed elsewhere. Reload to see the latest version."}
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)

BY_TRAM = TransitSuggestion(
    minutes=26,
    walking_minutes=9,
    distance_meters=3105,
    lines=[
        TransitLine(
            name="T1",
            vehicle="TRAM",
            color="#1f5faa",
            from_stop="Gülhane",
            to_stop="Karaköy",
            stop_count=3,
            minutes=11,
            path=[(41.01262, 28.981), (41.02218, 28.97636)],
        )
    ],
)


class FakeTransit:
    def __init__(self, answer: TransitSuggestion | Exception | None = BY_TRAM) -> None:
        self.answer = answer
        self.calls: list[tuple[Coordinate, Coordinate, datetime]] = []
        self.during_call: Callable[[], None] | None = None

    def transit(
        self,
        origin: Coordinate,
        destination: Coordinate,
        departure: datetime,
        *,
        timeout: float = 5.0,
    ) -> TransitSuggestion | None:
        self.calls.append((origin, destination, departure))
        if self.during_call is not None:
            self.during_call()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def transit_url(route_id: uuid.UUID | str, version: int | None = 1) -> str:
    """The route's transit address for the version the page shows (stored routes start at 1)."""
    query = "" if version is None else f"?version={version}"
    return f"{ROUTES}/{route_id}/transit{query}"


def driving(place_id: int) -> dict[str, Any]:
    return {**visit(place_id), "travel_minutes_from_previous": 15, "travel_mode": "driving"}


def walking(place_id: int) -> dict[str, Any]:
    return {**visit(place_id), "travel_minutes_from_previous": 10, "travel_mode": "walking"}


@pytest.fixture
def fake() -> FakeTransit:
    return FakeTransit()


@pytest.fixture
def transit_app(api_app: Any, fake: FakeTransit) -> Any:
    api_app.dependency_overrides[get_transit_client] = lambda: fake
    api_app.dependency_overrides[get_transit_cache] = TransitCache
    api_app.dependency_overrides[get_transit_calls] = TransitCalls
    return api_app


@pytest.fixture
def client(transit_app: Any) -> Iterator[TestClient]:
    with TestClient(transit_app) as client:
        yield client


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(elena.id))


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return {
        "hagia_sophia": add_place(db_session, "Ayasofya", lat=41.00862, lon=28.97802),
        "galata": add_place(db_session, "Galata Kulesi", lat=41.02567, lon=28.97412),
        "pera": add_place(db_session, "Pera Müzesi", lat=41.03215, lon=28.98375),
    }


def test_suggests_transit_for_the_driving_legs(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
    set_clock: Callable[[datetime], None],
) -> None:
    set_clock(datetime(2026, 12, 14, 12, 0, tzinfo=UTC))  # the trip on 26 Dec is ahead
    route = store_route(
        db_session,
        elena,
        [
            [
                visit(places["hagia_sophia"]),
                LUNCH,
                driving(places["galata"]),
                walking(places["pera"]),
            ]
        ],
    )

    response = client.get(transit_url(route.id), headers=as_elena)

    assert response.status_code == 200
    assert response.json() == {
        "version": 1,
        "available": True,
        "legs": [
            {
                "day_number": 1,
                "from_place_id": places["hagia_sophia"],
                "to_place_id": places["galata"],
                "to_position": 3,
                "status": "suggested",
                "suggestion": {
                    "minutes": 26,
                    "walking_minutes": 9,
                    "distance_meters": 3105,
                    "lines": [
                        {
                            "name": "T1",
                            "vehicle": "TRAM",
                            "color": "#1f5faa",
                            "from_stop": "Gülhane",
                            "to_stop": "Karaköy",
                            "stop_count": 3,
                            "minutes": 11,
                            "path": [[41.01262, 28.981], [41.02218, 28.97636]],
                        }
                    ],
                    "walks": [],
                },
                "estimated": False,
            },
            {
                "day_number": 1,
                "from_place_id": places["galata"],
                "to_place_id": places["pera"],
                "to_position": 4,
                # The planned walk of 10 min is shorter than 26 min by tram.
                "status": "walking_shorter",
                "suggestion": None,
                "estimated": False,
            },
        ],
    }
    # Both legs, from the places' stored coordinates; the first after the lunch (10:45 → 07:45).
    assert len(fake.calls) == 2
    [(origin, destination, departure)] = [
        call for call in fake.calls if call[1].lat == pytest.approx(41.02567)
    ]
    assert (origin.lat, origin.lon) == pytest.approx((41.00862, 28.97802))
    assert (destination.lat, destination.lon) == pytest.approx((41.02567, 28.97412))
    assert departure.astimezone(UTC).strftime("%H:%M") == "07:45"


def test_the_first_leg_leaves_the_accommodation(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    # PO decision 18 Dec: the accommodation's position goes to Google for the day's first leg.
    route = store_route(
        db_session,
        elena,
        [[driving(places["hagia_sophia"]), walking(places["galata"])]],
        accommodation=("Hotel in Sultanahmet", 41.0054, 28.9768),
    )

    response = client.get(transit_url(route.id), headers=as_elena)

    first = response.json()["legs"][0]
    assert (first["from_place_id"], first["to_place_id"], first["to_position"]) == (
        None,
        places["hagia_sophia"],
        1,
    )
    assert first["status"] == "suggested"
    origins = [(round(call[0].lat, 4), round(call[0].lon, 4)) for call in fake.calls]
    assert (41.0054, 28.9768) in origins


def test_without_a_key_the_route_has_no_transit_information(
    transit_app: Any,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
) -> None:
    transit_app.dependency_overrides[get_transit_client] = lambda: None
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    with TestClient(transit_app) as client:
        response = client.get(transit_url(route.id), headers=as_elena)

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert [leg["status"] for leg in body["legs"]] == ["unavailable"]


def test_google_failing_is_not_an_error(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    fake.answer = TransitUnavailableError("HTTP 500")
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    response = client.get(transit_url(route.id), headers=as_elena)

    assert response.status_code == 200
    assert response.json()["available"] is False


def test_another_users_route_is_not_found_and_google_is_not_asked(
    client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    other = make_user("other@example.com")
    route = store_route(
        db_session, other, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    response = client.get(transit_url(route.id), headers=as_elena)

    assert response.status_code == 404
    assert response.json() == ROUTE_NOT_FOUND
    assert fake.calls == []


def test_an_unknown_route_is_not_found(client: TestClient, as_elena: dict[str, str]) -> None:
    response = client.get(transit_url(uuid.uuid4()), headers=as_elena)

    assert response.status_code == 404
    assert response.json() == ROUTE_NOT_FOUND


def test_a_route_id_that_is_not_a_uuid_is_refused(
    client: TestClient, as_elena: dict[str, str]
) -> None:
    response = client.get(transit_url("not-a-uuid"), headers=as_elena)

    assert response.status_code == 422


def test_a_login_is_required(client: TestClient) -> None:
    response = client.get(transit_url(uuid.uuid4()))

    assert response.status_code == 401


def test_the_route_is_the_same_before_and_after_the_suggestions(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
) -> None:
    # Information only: order, times, legs, costs, totals and warnings stay as planned (FR-69).
    route = store_route(
        db_session,
        elena,
        [
            [
                visit(places["hagia_sophia"]),
                LUNCH,
                driving(places["galata"]),
                walking(places["pera"]),
            ]
        ],
    )
    before = client.get(f"{ROUTES}/{route.id}", headers=as_elena).json()

    assert client.get(transit_url(route.id), headers=as_elena).status_code == 200

    assert client.get(f"{ROUTES}/{route.id}", headers=as_elena).json() == before


def test_opening_the_route_again_asks_google_nothing_new(
    transit_app: Any,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    # One cache for the process, as in the app: the second opening answers from it.
    shared = TransitCache()
    transit_app.dependency_overrides[get_transit_cache] = lambda: shared
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    with TestClient(transit_app) as client:
        first = client.get(transit_url(route.id), headers=as_elena).json()
        second = client.get(transit_url(route.id), headers=as_elena).json()

    assert len(fake.calls) == 1
    assert second == first
    assert [leg["status"] for leg in second["legs"]] == ["suggested"]


def test_reading_changes_neither_version_nor_updated_at(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places["hagia_sophia"]), driving(places["galata"])]],
        updated_at=THREE_DAYS_AGO,
    )
    before = db_session.execute(
        text("SELECT version, updated_at FROM routes WHERE id = :id"), {"id": route.id}
    ).one()

    assert client.get(transit_url(route.id), headers=as_elena).status_code == 200

    after = db_session.execute(
        text("SELECT version, updated_at FROM routes WHERE id = :id"), {"id": route.id}
    ).one()
    assert after == before


# --- Version, caching and the daily number of requests (#219 review) ---------------------------


def test_a_version_that_is_not_the_stored_one_is_refused_before_google_is_asked(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    # The page shows version 1 while the route is already at 2 (changed in another tab).
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    for shown in (2, 7):
        response = client.get(transit_url(route.id, version=shown), headers=as_elena)
        assert response.status_code == 409
        assert response.json() == ROUTE_CHANGED
    assert fake.calls == []


def test_the_version_shown_is_required(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    for url in (transit_url(route.id, version=None), transit_url(route.id, version=0)):
        assert client.get(url, headers=as_elena).status_code == 422
    assert fake.calls == []


def test_another_users_route_is_not_found_even_with_another_version(
    client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    as_elena: dict[str, str],
    places: dict[str, int],
) -> None:
    # 404 before the version is compared, so a 409 never reveals another user's route.
    other = make_user("other@example.com")
    route = store_route(
        db_session, other, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    response = client.get(transit_url(route.id, version=5), headers=as_elena)

    assert response.status_code == 404


def test_the_answer_is_kept_by_no_browser_or_proxy(
    client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    places: dict[str, int],
) -> None:
    route = store_route(
        db_session, elena, [[visit(places["hagia_sophia"]), driving(places["galata"])]]
    )

    response = client.get(transit_url(route.id), headers=as_elena)

    assert response.headers["cache-control"] == "private, no-store"


def test_each_account_has_its_own_daily_number_of_google_requests(
    transit_app: Any,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    places: dict[str, int],
    fake: FakeTransit,
) -> None:
    # One cache and one count for the process, as in the app. One call at a time, so the legs
    # start in order and the first one takes the account's only call.
    calls, cache = TransitCalls(max_concurrent=1, per_account_per_day=1), TransitCache()
    transit_app.dependency_overrides[get_transit_calls] = lambda: calls
    transit_app.dependency_overrides[get_transit_cache] = lambda: cache
    days = [[visit(places["hagia_sophia"]), driving(places["galata"]), driving(places["pera"])]]
    deniz = make_user("deniz@example.com")
    elenas = store_route(db_session, elena, days)
    denizs = store_route(db_session, deniz, days)

    with TestClient(transit_app) as client:
        first = client.get(transit_url(elenas.id), headers=as_elena).json()
        other = client.get(transit_url(denizs.id), headers=bearer(issue_token(deniz.id))).json()

    assert [leg["status"] for leg in first["legs"]] == ["suggested", "limit_reached"]
    # Deniz's first leg is answered from the cache Elena filled, the second is his one request.
    assert [leg["status"] for leg in other["legs"]] == ["suggested", "suggested"]
    assert len(fake.calls) == 2


# --- With one session per request, as in the app -----------------------------------------------


@pytest.fixture
def committed_places(engine: Engine, session: Session) -> Iterator[dict[str, int]]:
    ids = {
        "hagia_sophia": add_place(session, "Ayasofya (transit)", lat=41.00862, lon=28.97802),
        "galata": add_place(session, "Galata Kulesi (transit)", lat=41.02567, lon=28.97412),
    }
    session.commit()
    yield ids
    session.rollback()
    with engine.begin() as connection:
        # The routes are deleted with their traveler (make_traveler) after this fixture ends,
        # so the stops go first.
        connection.execute(
            text("DELETE FROM route_stops WHERE place_id = ANY(:ids)"), {"ids": list(ids.values())}
        )
        connection.execute(
            text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": list(ids.values())}
        )


def test_the_route_is_not_held_while_google_is_asked(
    engine: Engine,
    api_settings: Any,
    session: Session,
    make_traveler: Callable[[], User],
    issue_token: Callable[..., str],
    committed_places: dict[str, int],
    fake: FakeTransit,
) -> None:
    """Google may take seconds; a change of the route meanwhile must not wait for it (FR-63)."""
    from app.db.session import get_db
    from app.main import create_app

    traveler = make_traveler()
    route = store_route(
        session,
        traveler,
        [[visit(committed_places["hagia_sophia"]), driving(committed_places["galata"])]],
    )
    session.commit()

    locked: list[bool] = []

    def try_to_lock() -> None:
        with Session(engine) as other:
            try:
                other.execute(text("SET LOCAL lock_timeout = '200ms'"))
                other.execute(
                    text("SELECT id FROM routes WHERE id = :id FOR UPDATE"), {"id": route.id}
                )
                locked.append(True)
            except OperationalError:
                locked.append(False)
            finally:
                other.rollback()

    def in_another_thread() -> None:
        thread = threading.Thread(target=try_to_lock)
        thread.start()
        thread.join(5)

    fake.during_call = in_another_thread

    app = create_app(api_settings)

    def one_session_per_request() -> Iterator[Session]:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = one_session_per_request
    app.dependency_overrides[get_transit_client] = lambda: fake
    app.dependency_overrides[get_transit_cache] = TransitCache
    app.dependency_overrides[get_transit_calls] = TransitCalls
    with TestClient(app) as client:
        response = client.get(transit_url(route.id), headers=bearer(issue_token(traveler.id)))

    assert response.status_code == 200
    assert locked == [True]
