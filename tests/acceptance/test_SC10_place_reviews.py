"""Acceptance tests: the @SC-10 scenarios of tests/acceptance/features/optional_extensions.feature.

Place ratings and reviews (FR-67, FR-68, US-25, UC-12, #173):
- Anyone can read reviews: Pierre Loti Hill with ratings 4 and 5 shows both reviews and average 4.5.
- Writing a review needs a login: a guest write is rejected with HTTP 401.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place

from app.models import PlaceReview, User

pytestmark = pytest.mark.integration

PLACES = "/api/v1/places"


def test_SC10_anyone_can_read_reviews(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
) -> None:
    """Scenario: Anyone can read reviews (@SC-10 @US-25 @FR-67)."""
    pierre_loti = add_place(db_session, "Pierre Loti Tepesi", name_en="Pierre Loti Hill")
    first = make_user("sc10-first@example.com")
    second = make_user("sc10-second@example.com")

    for user, rating in ((first, 4), (second, 5)):
        res = api_client.put(
            f"{PLACES}/{pierre_loti}/reviews/me",
            headers={"Authorization": f"Bearer {issue_token(user.id)}"},
            json={"rating": rating},
        )
        assert res.status_code == 200

    guest = api_client.get(f"{PLACES}/{pierre_loti}/reviews")

    assert guest.status_code == 200
    body = guest.json()
    assert body["review_count"] == 2
    assert body["average_rating"] == 4.5
    assert sorted(r["rating"] for r in body["reviews"]) == [4, 5]


def test_SC10_writing_a_review_needs_a_login(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Scenario: Writing a review needs a login (@SC-10 @US-25 @FR-67)."""
    pierre_loti = add_place(db_session, "Pierre Loti Tepesi", name_en="Pierre Loti Hill")

    response = api_client.put(
        f"{PLACES}/{pierre_loti}/reviews/me",
        json={"rating": 5, "comment": "Unauthenticated attempt"},
    )

    assert response.status_code == 401
    assert db_session.scalars(select(PlaceReview)).all() == []
