"""Acceptance tests: the @SC-08 scenarios of tests/acceptance/features/route_generation.feature
(WBS-4.4 B1 and B2, #108). The LLM is always scripted.

Each test is its scenario. "The route is built by Rotala's own ordering of the candidates" is
checked on the FR-26 step: `own_route` builds the visits from the candidates and the repair checks
them like an LLM answer (Q-74). "Elena sees 'Explanations are not available for this route'" is
the stored route-level warning `EXPLANATIONS_UNAVAILABLE`, which the frontend shows with that text
(Q-75, `frontend/src/routes/warnings.ts`).
"""

import uuid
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
    timed_out,
    use_llm,
)

from app.generation import checked_route
from app.models import LlmCall, Route
from app.route_engine.validate import Validation

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
FALLBACK_NOTICE = {"code": "EXPLANATIONS_UNAVAILABLE", "day": None, "position": None}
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
def own_ordering(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """Records Rotala's own route (`own_route`) and what the repair checked (`repair_route`)."""
    seen: dict[str, list[Any]] = {"own": [], "repaired": []}
    real_own, real_repair = checked_route.own_route, checked_route.repair_route

    def own(candidates: Any, *args: Any, **kwargs: Any) -> list[list[int]]:
        days = real_own(candidates, *args, **kwargs)
        seen["own"].append((list(candidates), days))
        return days

    def repair(visits: Any, *args: Any, **kwargs: Any) -> Any:
        repaired = real_repair(visits, *args, **kwargs)
        seen["repaired"].append(([list(day) for day in visits], repaired.validation))
        return repaired

    monkeypatch.setattr(checked_route, "own_route", own)
    monkeypatch.setattr(checked_route, "repair_route", repair)
    return seen


def assert_built_by_rotalas_own_ordering(body: dict[str, Any], seen: dict[str, list[Any]]) -> None:
    [(candidates, days)] = seen["own"]
    [(checked, validation)] = seen["repaired"]
    assert checked == days  # the own route goes through the same repair and checks (FR-26)
    assert isinstance(validation, Validation)
    visits = [s for d in body["route"]["days"] for s in d["stops"] if s["kind"] == "visit"]
    assert visits
    assert {s["place_id"] for s in visits} <= set(candidates)
    assert all(s["explanation"] is None for s in visits)  # no explanations (Q-78)


def assert_explanations_unavailable_shown(body: dict[str, Any]) -> None:
    # The route-level warning the page shows as "Explanations are not available for this route"
    assert body["route"]["warnings"][-1] == FALLBACK_NOTICE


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


def test_SC08_invalid_llm_answers_are_retried_and_then_replaced_by_rotalas_own_ordering(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: tuple[Any, dict[str, str]],
    own_ordering: dict[str, list[Any]],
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
    assert response.status_code == 201
    stored = select(func.count()).select_from(Route).where(Route.user_id == user.id)
    assert db_session.scalar(stored) == 1
    # And the route is built by Rotala's own ordering of the candidates
    assert_built_by_rotalas_own_ordering(response.json(), own_ordering)
    # And Elena sees "Explanations are not available for this route"
    assert_explanations_unavailable_shown(response.json())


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


def test_SC08_a_route_is_still_produced_when_both_providers_fail(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    elena: tuple[Any, dict[str, str]],
    own_ordering: dict[str, list[Any]],
) -> None:
    user, headers = elena
    # Given both LLM providers time out
    llm = ScriptedLLM(timed_out(MAIN))
    use_llm(api_app, llm)

    # When Elena's route is generated
    response = api_client.post(ROUTES, json=TRIP, headers=headers)

    assert llm.models[:2] == [MAIN, FALLBACK]  # every model of the chain was tried once
    assert len(set(llm.models)) == len(llm.models)
    assert response.status_code == 201
    body = response.json()
    # Then the route is built by Rotala's own ordering of the candidates
    assert_built_by_rotalas_own_ordering(body, own_ordering)
    # And it passes the same checks as any other route: the stored warnings are the checks'
    [(_, validation)] = own_ordering["repaired"]
    checks = [w.model_dump() for w in validation.warnings]
    assert body["route"]["warnings"] == [*checks, FALLBACK_NOTICE]
    assert "HOURS_UNKNOWN" in {w["code"] for w in checks}  # the test places have no hours
    # And Elena sees "Explanations are not available for this route"
    assert_explanations_unavailable_shown(body)
    route = db_session.get(Route, uuid.UUID(body["id"]))
    assert route is not None
    assert route.user_id == user.id
