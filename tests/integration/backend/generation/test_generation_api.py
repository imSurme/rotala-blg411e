"""POST /api/v1/routes generates and stores a draft route (WBS-4.4 B1, #108).

FR-22 (too few places, Q-76), FR-24/FR-25 (the LLM loop of #109), FR-27 (the draft), FR-28 (call
log linked to the draft), FR-29 (daily limit), Q-78 (explanations by place), NFR-04 (readable
503). B1 has no repair: without a usable LLM answer, or when a day does not fit, the answer is a
readable 503 until B2 builds Rotala's own route (FR-26, PO decision of 5 Dec).

The app and the test share one session (`db_session`), and the endpoint's own sessions run on
its connection (`share_sessions`), so everything is rolled back after each test. What other
sessions see (the count after a failed generation, parallel requests) is in
test_generation_sessions.py.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    candidate_ids,
    insert_places,
    rate_limited,
    route_from_prompt,
    share_sessions,
    timed_out,
    use_llm,
)

from app.api.routes import routes as routes_module
from app.generation import service
from app.llm.call_log import DbCallRecorder
from app.llm.route_generation import GENERATION_SECONDS
from app.models import LlmCall, Route, RouteStop, User

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
MAIN, FALLBACK = "gemini/gemini-3.5-flash-lite", "groq/openai/gpt-oss-120b"
# 12:00 in Istanbul on 18 December: 12 hours before midnight.
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 18)
TRIP: dict[str, Any] = {
    "start_date": "2026-12-21",
    "day_count": 3,
    "budget_try": "15000.00",
    "budget_level": "mid_range",
    "pace": "relaxed",
    "visitor_type": "foreign",
    "interests": ["museum", "palace"],
    "accommodation": {"lat": 41.0055, "lon": 28.9768, "name": "Hotel in Sultanahmet"},
}
UNAVAILABLE = "Rotala could not plan a route right now. Please try again in a few minutes."


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(NOW)


@pytest.fixture
def app(api_app: FastAPI, db_session: Session) -> FastAPI:
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def traveler(make_user: Callable[..., Any]) -> User:
    return make_user(f"elena-{uuid.uuid4().hex[:8]}@example.com")


@pytest.fixture
def headers(traveler: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(traveler.id)}"}


@pytest.fixture
def museums(db_session: Session) -> list[int]:
    return insert_places(db_session, 8, "museum")


def plan(api_client: TestClient, headers: dict[str, str], **changes: Any) -> Any:
    return api_client.post(ROUTES, json={**TRIP, **changes}, headers=headers)


def counts(db_session: Session, user: User) -> tuple[date | None, int, int]:
    row = db_session.execute(
        text("SELECT usage_day, generations, text_edits FROM users WHERE id = :id"),
        {"id": user.id},
    ).one()
    return row.usage_day, row.generations, row.text_edits


def set_counts(db_session: Session, user: User, day: date, generations: int) -> None:
    db_session.execute(
        text("UPDATE users SET usage_day = :d, generations = :g WHERE id = :id"),
        {"d": day, "g": generations, "id": user.id},
    )
    db_session.expire_all()  # the app reads the user from this session (one per request in prod)


def routes_of(db_session: Session, user: User) -> int:
    return db_session.scalar(
        select(func.count()).select_from(Route).where(Route.user_id == user.id)
    )


def call_rows(db_session: Session, before: int) -> list[LlmCall]:
    return list(
        db_session.scalars(select(LlmCall).where(LlmCall.id > before).order_by(LlmCall.id)).all()
    )


@pytest.fixture
def last_call_id(db_session: Session) -> int:
    return db_session.scalar(select(func.coalesce(func.max(LlmCall.id), 0)))


# --- 201: the draft (FR-27, FR-24, FR-25) ----------------------------------------------------


@pytest.mark.usefixtures("museums")
def test_a_valid_request_gets_201_with_the_stored_draft(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=2)))

    response = plan(api_client, headers)

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["version"], body["title"]) == ("draft", 1, None)
    route = db_session.get(Route, uuid.UUID(body["id"]))
    assert route is not None
    assert (route.user_id, route.status, route.day_count) == (traveler.id, "draft", 3)
    assert [day["day_number"] for day in body["route"]["days"]] == [1, 2, 3]
    visits = [s for d in body["route"]["days"] for s in d["stops"] if s["kind"] == "visit"]
    assert len(visits) == 6
    assert set(body["trip"]["interests"]) == {"museum", "palace"}


def test_only_candidates_are_sent_and_the_accommodation_never_is(
    app: FastAPI, api_client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    museums = insert_places(db_session, 4, "museum")
    insert_places(db_session, 3, "market")  # not an interest: never a candidate
    llm = ScriptedLLM(route_from_prompt(per_day=1))
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 201
    [(_, messages)] = llm.calls
    sent = " ".join(message["content"] for message in messages)
    assert "Sultanahmet" not in sent  # NFR-15
    assert "41.0055" not in sent
    assert set(candidate_ids(messages)) == set(museums)


@pytest.mark.usefixtures("museums")
def test_the_route_keeps_the_validation_warnings(
    app: FastAPI, api_client: TestClient, headers: dict[str, str]
) -> None:
    # B1 has no repair: the checks run and their findings stay on the route as warnings.
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=2)))

    response = plan(api_client, headers)

    assert response.status_code == 201
    codes = {warning["code"] for warning in response.json()["route"]["warnings"]}
    assert "HOURS_UNKNOWN" in codes  # the test places have no known hours


# --- Q-78: explanations by place --------------------------------------------------------------


@pytest.mark.usefixtures("museums")
def test_each_visit_keeps_the_explanation_the_llm_wrote_for_its_place(
    app: FastAPI, api_client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    ids = insert_places(db_session, 3, "palace")
    use_llm(
        app,
        ScriptedLLM(
            # The days in another order than the candidates, so position never decides.
            answer([ids[2]], [ids[0]], [ids[1]], explanation=lambda p: f"Why place {p} fits.")
        ),
    )

    response = plan(api_client, headers)

    assert response.status_code == 201
    stops = db_session.scalars(
        select(RouteStop).where(RouteStop.route_id == uuid.UUID(response.json()["id"]))
    ).all()
    visits = {stop.place_id: stop.explanation for stop in stops if stop.kind == "visit"}
    assert visits == {p: f"Why place {p} fits." for p in ids}
    assert all(stop.explanation is None for stop in stops if stop.kind == "meal")


# --- FR-28: the call log is linked to the draft ------------------------------------------------


@pytest.mark.usefixtures("museums")
def test_every_llm_call_of_the_generation_is_linked_to_the_draft(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    last_call_id: int,
) -> None:
    llm = ScriptedLLM(rate_limited(MAIN), "not json", route_from_prompt(per_day=2))
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 201
    rows = call_rows(db_session, last_call_id)
    assert [(row.model, row.outcome) for row in rows] == [
        (MAIN, "rate_limited"),
        (FALLBACK, "invalid_output"),
        (MAIN, "ok"),
    ]
    assert {row.route_id for row in rows} == {uuid.UUID(response.json()["id"])}


# --- Q-76 / FR-22: too few places ---------------------------------------------------------------


def test_fewer_places_than_days_get_422_without_an_llm_call_or_a_count(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    last_call_id: int,
) -> None:
    insert_places(db_session, 2, "market")
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)

    response = plan(api_client, headers, interests=["market"])

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "too_few_places",
                "loc": ["body", "interests"],
                "msg": "Too few places match your interests for a 3-day trip. "
                "Choose more interests or fewer days.",
            }
        ]
    }
    assert llm.calls == []
    assert counts(db_session, traveler) == (None, 0, 0)
    assert routes_of(db_session, traveler) == 0
    assert call_rows(db_session, last_call_id) == []


def test_as_many_places_as_days_are_enough(
    app: FastAPI, api_client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    insert_places(db_session, 3, "market")
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=1)))

    assert plan(api_client, headers, interests=["market"]).status_code == 201


# --- FR-29: the daily limit --------------------------------------------------------------------


@pytest.mark.usefixtures("museums")
def test_a_generation_is_counted_for_today(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201

    assert counts(db_session, traveler) == (TODAY, 1, 0)


@pytest.mark.usefixtures("museums")
def test_at_the_limit_the_answer_is_429_until_midnight_in_istanbul(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_counts(db_session, traveler, TODAY, 5)
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)
    selections: list[Any] = []
    monkeypatch.setattr(service, "select_candidates", lambda *a, **k: selections.append(a))

    response = plan(api_client, headers)

    assert response.status_code == 429
    assert selections == []  # refused before candidates and travel times are loaded
    assert response.json() == {
        "detail": "You have planned 5 routes today. You can plan again after midnight, "
        "Istanbul time."
    }
    assert response.headers["Retry-After"] == str(12 * 3600)
    assert llm.calls == []
    assert counts(db_session, traveler) == (TODAY, 5, 0)
    assert routes_of(db_session, traveler) == 0


@pytest.mark.usefixtures("museums")
def test_yesterdays_generations_do_not_count_today(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    db_session.execute(
        text("UPDATE users SET usage_day = :d, generations = 5, text_edits = 20 WHERE id = :id"),
        {"d": date(2026, 12, 17), "id": traveler.id},
    )
    db_session.expire_all()
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201

    assert counts(db_session, traveler) == (TODAY, 1, 0)


@pytest.mark.usefixtures("museums")
def test_the_limit_comes_from_the_setting(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"route_generations_per_day": 2})
    set_counts(db_session, traveler, TODAY, 1)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201
    response = plan(api_client, headers)

    assert response.status_code == 429
    assert response.json()["detail"].startswith("You have planned 2 routes today.")
    assert counts(db_session, traveler) == (TODAY, 2, 0)


@pytest.mark.usefixtures("museums")
def test_a_limit_of_one_route_is_said_in_the_singular(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"route_generations_per_day": 1})
    set_counts(db_session, traveler, TODAY, 1)

    response = plan(api_client, headers)

    assert response.status_code == 429
    assert response.json()["detail"].startswith("You have planned 1 route today.")


@pytest.mark.usefixtures("museums")
def test_the_count_is_checked_again_when_it_is_added(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Another request used the last generation after this one's early check (FR-29): the
    # UPDATE that adds the count refuses it, before any LLM call.
    real_select = service.select_candidates

    def select_then_other_request(*args: Any, **kwargs: Any) -> Any:
        set_counts(db_session, traveler, TODAY, 5)
        return real_select(*args, **kwargs)

    monkeypatch.setattr(service, "select_candidates", select_then_other_request)
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 429
    assert llm.calls == []
    assert counts(db_session, traveler) == (TODAY, 5, 0)


# --- B1 without a usable answer: readable 503 (NFR-04; FR-26's own route comes in B2) ----------


@pytest.mark.usefixtures("museums")
@pytest.mark.parametrize(
    ("steps", "calls"),
    [
        (("not json",), 3),  # invalid_output: three invalid answers (FR-25)
        ((timed_out(MAIN),), 3),  # no_provider: every model of the chain failed (FR-26)
    ],
    ids=["invalid_output", "no_provider"],
)
def test_without_a_usable_answer_the_answer_is_a_readable_503_and_the_count_stays(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    last_call_id: int,
    steps: tuple[Any, ...],
    calls: int,
) -> None:
    llm = ScriptedLLM(*steps)
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert len(llm.calls) == calls
    assert routes_of(db_session, traveler) == 0
    assert counts(db_session, traveler) == (TODAY, 1, 0)  # counted at the first LLM call
    rows = call_rows(db_session, last_call_id)
    assert len(rows) == calls
    assert {row.route_id for row in rows} == {None}


def test_a_day_that_does_not_fit_gets_503_and_a_warning_in_the_log(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    # 13 visits of 5 hours cannot fit before 48:00 (FR-36); B1 has no repair to fix it.
    ids = insert_places(db_session, 14, "museum", visit_minutes=300)
    use_llm(app, ScriptedLLM(answer(ids[:1], ids[1:14])))
    caplog.set_level(logging.WARNING, logger="app.generation.service")

    response = plan(api_client, headers, day_count=2)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert routes_of(db_session, traveler) == 0
    [record] = [r for r in caplog.records if r.name == "app.generation.service"]
    assert "day_does_not_fit" in record.getMessage()
    assert "day 2" in record.getMessage()
    assert traveler.email not in record.getMessage()


@pytest.mark.usefixtures("museums")
def test_a_call_log_that_cannot_be_written_gives_a_readable_503(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(self: DbCallRecorder, records: Any) -> None:
        raise OperationalError("INSERT INTO llm_calls", {}, Exception("database is gone"))

    monkeypatch.setattr(DbCallRecorder, "__call__", broken)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert routes_of(db_session, traveler) == 0


# --- BR-12: one deadline for the LLM calls ----------------------------------------------------


@pytest.mark.usefixtures("museums")
def test_the_llm_calls_end_25_seconds_after_the_request_started(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[float] = []
    deadlines: list[float] = []
    real_generate_route, real_llm_route = service.generate_route, service.generate_llm_route

    def spy_route(*args: Any, **kwargs: Any) -> Any:
        started.append(kwargs["started"])
        return real_generate_route(*args, **kwargs)

    def spy_llm(*args: Any, deadline: float, **kwargs: Any) -> Any:
        deadlines.append(deadline)
        return real_llm_route(*args, deadline=deadline, **kwargs)

    monkeypatch.setattr(routes_module, "generate_route", spy_route)
    monkeypatch.setattr(service, "generate_llm_route", spy_llm)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201
    assert deadlines == [started[0] + GENERATION_SECONDS]
