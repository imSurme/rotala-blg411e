"""All reviews of the traveler, for the account page (CR-19, FR-67)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place

from app.models import PlaceReview

pytestmark = pytest.mark.integration


def test_only_my_reviews_are_listed_last_changed_first(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    elena, caner = make_user("elena@example.com"), make_user("caner@example.com")
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    closed = add_place(db_session, "Kapanan Müze", active=False)
    old, new = datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 20, tzinfo=UTC)
    db_session.add_all(
        [
            PlaceReview(user_id=elena.id, place_id=tower, rating=5, comment="View", updated_at=old),
            PlaceReview(user_id=elena.id, place_id=closed, rating=2, updated_at=new),
            PlaceReview(user_id=caner.id, place_id=tower, rating=1, comment="Queue"),
        ]
    )
    db_session.flush()

    response = api_client.get(
        "/api/v1/account/reviews", headers={"Authorization": f"Bearer {issue_token(elena.id)}"}
    )

    assert response.status_code == 200
    reviews = response.json()["reviews"]
    assert [datetime.fromisoformat(review.pop("updated_at")) for review in reviews] == [new, old]
    assert reviews == [
        {
            "place_id": closed,
            "name": "Kapanan Müze",
            "name_en": None,
            "is_active": False,
            "rating": 2,
            "comment": None,
        },
        {
            "place_id": tower,
            "name": "Galata Kulesi",
            "name_en": "Galata Tower",
            "is_active": True,
            "rating": 5,
            "comment": "View",
        },
    ]
