"""Acceptance tests: the @SC-08 scenarios of tests/acceptance/features/route_generation.feature,
as far as WBS-4.4 B1 (#108) covers them. The LLM is always scripted.

Each test is its scenario. B1 has no FR-26 route yet, so the steps "the route is built by
Rotala's own ordering" and "Elena sees 'Explanations are not available for this route'", and the
scenario "A route is still produced when both providers fail", are written in B2 (Q-74, Q-75).
B1's temporary 503 is tested in tests/integration/backend/generation/test_generation_api.py.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    offline,
    rate_limited,
    route_from_prompt,
    share_sessions,
    use_llm,
)

from app.models import LlmCall, Route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
MAIN, FALLBACK = "gemini/gemini-3.5-flash-lite", "groq/openai/gpt-oss-120b"
TRIP: dict[str, Any] = {
    "start_date": "2026-12-26",
    "day_count": 2,
    "budget_try": "10000.00",
    "budget_level": "mid_range",
    "pace": "relaxed",
    "interests": ["museum"],
}


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """No ORS key: the scenarios never call OpenRouteService."""
    return offline(api_settings)


@pytest.fixture
def elena(
    api_app: FastAPI,
    db_session: Session,
    make_user: Callable[..., Any],
    make_place: Callable[..., int],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> tuple[Any, dict[str, str]]:
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))
    share_sessions(api_app, db_session)
    for n in range(4):
        make_place(f"Museum {n}", "museum")
    user = make_user("elena@example.com")
    return user, {"Authorization": f"Bearer {issue_token(user.id)}"}


def test_SC08_invalid_llm_answers_are_asked_3_times_in_total(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: tuple[Any, dict[str, str]],
) -> None:
    user, headers = elena
    # Given the LLM answers every request with a place that is not a candidate
    llm = ScriptedLLM(answer([999_999_001], [999_999_002]))
    use_llm(api_app, llm)

    # When Elena's route is generated
    response = api_client.post(ROUTES, json=TRIP, headers=headers)

    # Then the LLM was asked 3 times in total: the same model again with the error (FR-25),
    # not the next model of the chain
    assert llm.models == [MAIN, MAIN, MAIN]
    assert all("not valid" in messages[-1]["content"] for _, messages in llm.calls[1:])
    # B1 stores no route without a usable answer and answers with a readable 503 (NFR-04)
    assert response.status_code == 503
    stored = select(func.count()).select_from(Route).where(Route.user_id == user.id)
    assert db_session.scalar(stored) == 0
    # The remaining steps (Rotala's own ordering, "Explanations are not available for this
    # route") come with WBS-4.4 B2 (FR-26, Q-74, Q-75).


def test_SC08_the_fallback_provider_is_used_when_the_main_provider_is_rate_limited(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: tuple[Any, dict[str, str]],
) -> None:
    _, headers = elena
    llm = ScriptedLLM(rate_limited(MAIN), route_from_prompt(per_day=2))
    use_llm(api_app, llm)

    response = api_client.post(ROUTES, json=TRIP, headers=headers)

    assert llm.models == [MAIN, FALLBACK]
    assert response.status_code == 201  # Elena sees her route without an error message
    route_id = response.json()["id"]
    ok = select(LlmCall.model).where(LlmCall.route_id == route_id, LlmCall.outcome == "ok")
    assert db_session.scalars(ok).all() == [FALLBACK]
