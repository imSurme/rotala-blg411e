"""Acceptance test: the @SC-05 scenario of tests/acceptance/features/route_generation.feature,
the daily limit of route generations (FR-29; WBS-4.4 B1, #108). The LLM is always scripted.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    offline,
    route_from_prompt,
    share_sessions,
    use_llm,
)

from app.models import Route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
TRIP: dict[str, Any] = {
    "start_date": "2026-12-20",
    "day_count": 1,
    "budget_try": "3000.00",
    "budget_level": "economy",
    "pace": "normal",
    "interests": ["park"],
}


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """And the daily limit is set to 2 route generations per traveler (no ORS key: offline)."""
    return offline(api_settings).model_copy(update={"route_generations_per_day": 2})


def test_SC05_the_daily_limit_of_route_generations_is_reached(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    make_place: Callable[..., int],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> None:
    # Given Caner is logged in (at 22:30 in Istanbul) and has generated 2 routes today
    set_clock(datetime(2026, 12, 18, 19, 30, tzinfo=UTC))
    share_sessions(api_app, db_session)
    caner = make_user("caner@example.com")
    db_session.execute(
        text("UPDATE users SET usage_day = :d, generations = 2 WHERE id = :id"),
        {"d": date(2026, 12, 18), "id": caner.id},
    )
    db_session.expire_all()  # the app reads Caner from this session
    make_place("Gülhane Parkı", "park")
    llm = ScriptedLLM(route_from_prompt(per_day=1))
    use_llm(api_app, llm)

    # When he requests another route
    response = api_client.post(
        ROUTES, json=TRIP, headers={"Authorization": f"Bearer {issue_token(caner.id)}"}
    )

    # Then no route is generated
    assert response.status_code == 429
    assert llm.calls == []
    count = select(func.count()).select_from(Route).where(Route.user_id == caner.id)
    assert db_session.scalar(count) == 0
    # And he is told that he can generate routes again after midnight, Istanbul time
    assert response.json()["detail"] == (
        "You have planned 2 routes today. You can plan again after midnight, Istanbul time."
    )
    assert response.headers["Retry-After"] == str(90 * 60)
