"""POST /api/v1/routes with a real login and database (WBS-3.1, issue #41; FR-18, FR-14)."""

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
REQUIRED_ONLY: dict[str, Any] = {
    "start_date": "2026-12-18",
    "day_count": 1,
    "budget_try": 2500,
    "budget_level": "economy",
    "pace": "relaxed",
    "interests": ["park"],
}


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))


def test_a_valid_request_without_matching_places_stores_no_route(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    # The test database has no parks: FR-22 gives no route (Q-76). Generation with places and a
    # scripted LLM is tested in tests/integration/backend/generation/ (WBS-4.4).
    user = make_user("caner@example.com")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}

    response = api_client.post(ROUTES, json=REQUIRED_ONLY, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "too_few_places"
    assert db_session.scalar(select(func.count()).select_from(Route)) == 0


def test_the_token_of_a_deleted_account_gets_401(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    user = make_user("caner@example.com")
    token = issue_token(user.id)
    db_session.delete(user)
    db_session.flush()

    response = api_client.post(
        ROUTES, json=REQUIRED_ONLY, headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
