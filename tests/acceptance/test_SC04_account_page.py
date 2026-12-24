"""Acceptance tests: the account page scenarios (@US-28) of accounts.feature.

Covered here: FR-72 to FR-75 (WBS-2.3, CR-19, #274) through the endpoints the page reads. How the
page shows them, and FR-71, are tested in tests/unit/frontend/account*.test.tsx.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

from app.models import PlaceReview

pytestmark = pytest.mark.integration

ACCOUNT = "/api/v1/account"


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def caner(make_user: Callable[..., Any]) -> Any:
    return make_user("caner@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id, datetime.now(UTC))}"}


def test_SC04_the_account_page_shows_each_place_of_the_saved_routes_once(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    # Given Elena's saved routes "Cultural Istanbul" and "Spring visit" both contain "Galata Tower"
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    for title in ("Cultural Istanbul", "Spring visit"):
        store_route(db_session, elena, [[visit(tower)]], title=title)
    # And her draft contains "Pera Museum"
    museum = add_place(db_session, "Pera Müzesi", name_en="Pera Museum")
    store_route(db_session, elena, [[visit(museum)]])

    # When she opens the account page
    response = api_client.get(f"{ACCOUNT}/places", headers=as_elena)

    # Then the map of her places shows "Galata Tower" once
    # And it does not show "Pera Museum"
    assert response.status_code == 200, response.text
    assert [place["name_en"] for place in response.json()["places"]] == ["Galata Tower"]


def test_SC04_the_account_page_shows_what_is_left_of_todays_limits(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    set_clock: Callable[[datetime], None],
) -> None:
    # Given Elena has generated 3 of 5 routes and sent 43 of 50 assistant messages today
    noon = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
    set_clock(noon)
    elena.usage_day, elena.generations, elena.text_edits = noon.date(), 3, 43
    db_session.flush()

    # When she opens the account page
    response = api_client.get(f"{ACCOUNT}/usage", headers=as_elena)

    # Then it shows that 2 routes and 7 messages are left today
    assert response.status_code == 200, response.text
    assert response.json() == {
        "routes": {"left": 2, "limit": 5},
        "messages": {"left": 7, "limit": 50},
    }


def test_SC04_the_account_page_lists_only_the_travelers_own_reviews(
    api_client: TestClient, db_session: Session, elena: Any, caner: Any, as_elena: dict[str, str]
) -> None:
    # Given Elena reviewed "Galata Tower" with 4 stars
    # And Caner reviewed "Galata Tower" with 1 star
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    db_session.add_all(
        PlaceReview(user_id=user.id, place_id=tower, rating=rating)
        for user, rating in [(elena, 4), (caner, 1)]
    )
    db_session.flush()

    # When Elena opens the account page
    reviews = api_client.get(f"{ACCOUNT}/reviews", headers=as_elena).json()["reviews"]

    # Then it lists her review with 4 stars and not Caner's
    assert [(review["name_en"], review["rating"]) for review in reviews] == [("Galata Tower", 4)]

    # And after she deletes it there, the list is empty
    deleted = api_client.delete(f"/api/v1/places/{tower}/reviews/me", headers=as_elena)
    assert deleted.is_success, deleted.text
    assert api_client.get(f"{ACCOUNT}/reviews", headers=as_elena).json() == {"reviews": []}


def test_SC04_a_traveler_downloads_their_own_data(
    api_client: TestClient, db_session: Session, elena: Any, caner: Any, as_elena: dict[str, str]
) -> None:
    # Given Elena has the saved route "Cultural Istanbul" and a review of "Galata Tower"
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    store_route(db_session, elena, [[visit(tower)]], title="Cultural Istanbul")
    db_session.add(PlaceReview(user_id=elena.id, place_id=tower, rating=4))
    # And Caner has the saved route "Caner's weekend"
    store_route(db_session, caner, [[visit(tower)]], title="Caner's weekend")
    db_session.flush()

    # When Elena downloads her data
    response = api_client.get(f"{ACCOUNT}/export", headers=as_elena)

    # Then the file contains her e-mail address, her route and her review
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["account"]["email"] == "elena@example.com"
    assert [route["title"] for route in data["routes"]] == ["Cultural Istanbul"]
    assert [review["name_en"] for review in data["reviews"]] == ["Galata Tower"]
    # And it contains neither her password hash nor anything of Caner's
    assert elena.password_hash not in response.text
    assert "caner" not in response.text.lower()
