"""The visits a traveler marked as visited during the trip (FR-81, CR-21, #299)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

from app.models import Place, Route, VisitedPlace

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def headers(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id)}"}


@pytest.fixture
def places(db_session: Session) -> tuple[int, int]:
    return add_place(db_session, "Galata Kulesi"), add_place(db_session, "Pera Müzesi")


def marks(db: Session) -> int | None:
    return db.scalar(select(func.count()).select_from(VisitedPlace))


def test_a_visit_is_marked_once_shown_with_the_route_and_taken_back(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    headers: dict[str, str],
    places: tuple[int, int],
) -> None:
    tower, museum = places
    route = store_route(db_session, elena, [[visit(museum), visit(tower)]], title="Trip")
    url = f"{ROUTES}/{route.id}"
    assert api_client.get(url, headers=headers).json()["visited_place_ids"] == []

    for _ in range(2):  # marking again changes nothing
        response = api_client.put(f"{url}/visited/{tower}", headers=headers)
        assert (response.status_code, response.json()) == (200, {"place_ids": [tower]})

    assert api_client.get(url, headers=headers).json()["visited_place_ids"] == [tower]
    api_client.put(f"{url}/visited/{museum}", headers=headers)
    for _ in range(2):
        response = api_client.delete(f"{url}/visited/{tower}", headers=headers)
        assert (response.status_code, response.json()) == (200, {"place_ids": [museum]})


def test_a_mark_changes_neither_the_version_nor_the_time_of_the_last_change(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    headers: dict[str, str],
    places: tuple[int, int],
) -> None:
    route = store_route(
        db_session, elena, [[visit(places[0])]], title="Trip", updated_at=THREE_DAYS_AGO
    )
    before = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()

    assert api_client.put(f"{ROUTES}/{route.id}/visited/{places[0]}", headers=headers).is_success

    after = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()
    assert after == {**before, "visited_place_ids": [places[0]]}


def test_only_a_visit_of_the_route_can_be_marked(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    headers: dict[str, str],
    places: tuple[int, int],
) -> None:
    route = store_route(db_session, elena, [[visit(places[0])]], title="Trip")

    for place_id in (places[1], 999_999_999):
        response = api_client.put(f"{ROUTES}/{route.id}/visited/{place_id}", headers=headers)
        assert response.status_code == 404
        assert response.json() == {"detail": "Place not found in this route"}
    for place_id in ("0", "x", str(2**63)):
        response = api_client.put(f"{ROUTES}/{route.id}/visited/{place_id}", headers=headers)
        assert response.status_code == 422
    assert marks(db_session) == 0


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_another_travelers_route_and_a_request_without_a_login_are_refused(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    headers: dict[str, str],
    places: tuple[int, int],
    method: str,
) -> None:
    caner = make_user("caner@example.com")
    route = store_route(db_session, caner, [[visit(places[0])]], title="Caner's weekend")
    db_session.add(VisitedPlace(route_id=route.id, place_id=places[0]))
    db_session.flush()

    for route_id in (route.id, uuid.uuid4()):
        url = f"{ROUTES}/{route_id}/visited/{places[0]}"
        response = api_client.request(method, url, headers=headers)
        assert (response.status_code, response.json()) == (404, {"detail": "Route not found"})
        assert api_client.request(method, url).status_code == 401
    assert marks(db_session) == 1


def test_a_closed_place_can_be_marked_and_a_mark_of_a_removed_visit_is_not_shown(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    headers: dict[str, str],
    places: tuple[int, int],
) -> None:
    tower, museum = places
    route = store_route(db_session, elena, [[visit(tower), visit(museum)]], title="Trip")
    url = f"{ROUTES}/{route.id}"
    db_session.get_one(Place, tower).is_active = False  # closed after the traveler was there
    db_session.flush()
    for place_id in places:
        assert api_client.put(f"{url}/visited/{place_id}", headers=headers).is_success

    removed = api_client.delete(f"{url}/visits/{tower}?version=1", headers=headers)

    assert removed.status_code == 200, removed.text
    assert removed.json()["visited_place_ids"] == [museum]


def test_the_marks_go_with_the_route_and_are_in_the_download(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    headers: dict[str, str],
    places: tuple[int, int],
) -> None:
    route = store_route(db_session, elena, [[visit(places[0])]], title="Trip")
    api_client.put(f"{ROUTES}/{route.id}/visited/{places[0]}", headers=headers)
    exported = api_client.get("/api/v1/account/export", headers=headers).json()
    assert exported["routes"][0]["visited_place_ids"] == [places[0]]

    deleted = api_client.delete(f"{ROUTES}/{route.id}?version=1", headers=headers)

    assert deleted.status_code == 204
    assert db_session.scalar(select(func.count()).select_from(Route)) == 0
    assert marks(db_session) == 0
