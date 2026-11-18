"""Acceptance tests: the @SC-05 scenarios of tests/acceptance/features/trip_request.feature."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"

# A request that is valid on 2026-12-18; each example changes one field.
VALID: dict[str, Any] = {
    "start_date": "2026-12-20",
    "day_count": 3,
    "budget_try": "6000.00",
    "budget_level": "mid_range",
    "pace": "normal",
    "visitor_type": "foreign",
    "interests": ["museum", "palace", "historic"],
    "accommodation": {"lat": 41.0369, "lon": 28.9850, "name": "Hotel in Taksim"},
}


@pytest.fixture
def caner(
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> tuple[Any, dict[str, str]]:
    """Background: Caner is logged in, and today is 2026-12-18 in Istanbul."""
    user = make_user("caner@example.com")
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))
    return user, {"Authorization": f"Bearer {issue_token(user.id)}"}


def routes_of(db: Session, user: Any) -> int:
    return db.scalar(select(func.count()).select_from(Route).where(Route.user_id == user.id))


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("start_date", "2026-12-17", "The start date cannot be in the past"),
        ("day_count", 0, "Choose between 1 and 7 days"),
        ("day_count", 8, "Choose between 1 and 7 days"),
        ("budget_try", "0", "Enter a budget greater than 0 TL"),
        ("interests", [], "Choose at least one interest"),
        ("accommodation", {"lat": 39.93, "lon": 32.86}, "The accommodation must be in Istanbul"),
    ],
    ids=["start date", "0 days", "8 days", "budget", "interests", "accommodation in Ankara"],
)
def test_SC05_an_invalid_trip_request_is_rejected_with_a_message_for_the_field(
    api_client: TestClient,
    db_session: Session,
    caner: tuple[Any, dict[str, str]],
    field: str,
    value: Any,
    message: str,
) -> None:
    user, headers = caner

    # When he submits a trip request whose <field> is <value>
    response = api_client.post(ROUTES, json={**VALID, field: value}, headers=headers)

    # Then no route is generated
    assert response.status_code == 422
    assert routes_of(db_session, user) == 0
    # And the <field> field says "<message>"
    (error,) = response.json()["detail"]
    assert (error["loc"], error["msg"]) == (["body", field], message)


def test_SC05_entered_values_are_kept_after_a_rejection(
    api_client: TestClient, db_session: Session, caner: tuple[Any, dict[str, str]]
) -> None:
    user, headers = caner
    # Given Caner filled in the trip form with budget 3000 and no interest
    body = {**VALID, "budget_try": "3000", "interests": []}

    # When he submits the form
    response = api_client.post(ROUTES, json=body, headers=headers)

    # Then the interests field shows an error
    assert response.status_code == 422
    assert routes_of(db_session, user) == 0
    # And the budget field still shows 3000: the API names only the interests, so the form
    # keeps every value and marks one field (FR-20; the form itself is tested in WBS-3.2).
    assert [error["loc"] for error in response.json()["detail"]] == [["body", "interests"]]
