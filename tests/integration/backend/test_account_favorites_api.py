"""The traveler's favorite places (CR-19, #173)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place

from app.models import PlaceFavorite

pytestmark = pytest.mark.integration

FAVORITES = "/api/v1/account/favorites"


@pytest.fixture
def headers_of(
    make_user: Callable[..., Any], issue_token: Callable[..., str]
) -> Callable[[str], dict[str, str]]:
    def make(email: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {issue_token(make_user(email).id)}"}

    return make


def ids(client: TestClient, headers: dict[str, str]) -> list[int]:
    response = client.get(FAVORITES, headers=headers)
    assert response.status_code == 200
    return [favorite["place_id"] for favorite in response.json()["favorites"]]


def test_favorites_are_added_once_listed_and_removed_per_traveler(
    api_client: TestClient, db_session: Session, headers_of: Callable[[str], dict[str, str]]
) -> None:
    elena, caner = headers_of("elena@example.com"), headers_of("caner@example.com")
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower", category="viewpoint")

    for _ in range(2):  # adding again changes nothing
        assert api_client.put(f"{FAVORITES}/{tower}", headers=elena).status_code == 200

    assert api_client.get(FAVORITES, headers=elena).json() == {
        "favorites": [
            {
                "place_id": tower,
                "name": "Galata Kulesi",
                "name_en": "Galata Tower",
                "category_code": "viewpoint",
                "is_active": True,
            }
        ]
    }
    assert ids(api_client, caner) == []
    exported = api_client.get("/api/v1/account/export", headers=elena).json()
    assert [favorite["place_id"] for favorite in exported["favorites"]] == [tower]
    api_client.delete(f"{FAVORITES}/{tower}", headers=caner)
    assert ids(api_client, elena) == [tower]
    for _ in range(2):
        assert api_client.delete(f"{FAVORITES}/{tower}", headers=elena).status_code == 200
    assert ids(api_client, elena) == []


def test_a_place_that_is_not_there_or_not_active_cannot_be_added(
    api_client: TestClient, db_session: Session, headers_of: Callable[[str], dict[str, str]]
) -> None:
    elena = headers_of("elena@example.com")
    closed = add_place(db_session, "Kapanan Müze", active=False)

    for place_id in (closed, 999_999_999):
        response = api_client.put(f"{FAVORITES}/{place_id}", headers=elena)
        assert (response.status_code, response.json()) == (404, {"detail": "Place not found"})


def test_a_favorite_that_was_deactivated_later_is_marked_and_can_be_removed(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    user = make_user("elena@example.com")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}
    closed = add_place(db_session, "Kapanan Müze", active=False)
    db_session.add(PlaceFavorite(user_id=user.id, place_id=closed))
    db_session.flush()

    [favorite] = api_client.get(FAVORITES, headers=headers).json()["favorites"]

    assert favorite["is_active"] is False
    assert api_client.delete(f"{FAVORITES}/{closed}", headers=headers).json() == {"favorites": []}


def test_favorites_go_with_the_account(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    user = make_user("elena@example.com")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}
    tower = add_place(db_session, "Galata Kulesi")
    api_client.put(f"{FAVORITES}/{tower}", headers=headers)

    deleted = api_client.post(
        "/api/v1/account/delete", json={"password": "correct horse battery"}, headers=headers
    )

    assert deleted.status_code == 204
    assert db_session.scalar(select(func.count()).select_from(PlaceFavorite)) == 0
