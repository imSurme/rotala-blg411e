"""POST /api/v1/routes generates and stores a draft route (WBS-4.4 B1 and B2, #108).

FR-22 (too few places, Q-76), FR-24/FR-25 (the LLM loop of #109), FR-27 (the draft), FR-28 (call
log linked to the draft), FR-29 (daily limit), Q-78 (explanations by place), NFR-04 (readable
503). B2 adds the repair (FR-38 to FR-40) and Rotala's own route when no usable LLM answer comes
(FR-26, Q-74, Q-75), also when the LLM's answer still has a day that does not fit after the
repair (Q-87); only a day of Rotala's own route that still does not fit is a readable 503.

The app and the test share one session (`db_session`), and the endpoint's own sessions run on
its connection (`share_sessions`), so everything is rolled back after each test. What other
sessions see (the count after a failed generation, parallel requests) is in
test_generation_sessions.py.
"""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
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
    insert_place,
    insert_places,
    prompt_data,
    rate_limited,
    route_from_prompt,
    share_sessions,
    timed_out,
    use_llm,
)

from app.api.routes import routes as routes_module
from app.generation import checked_route, service
from app.llm.call_log import DbCallRecorder
from app.llm.route_generation import GENERATION_SECONDS, REPAIR_SECONDS
from app.models import LlmCall, Route, RouteStop, User
from app.saved_routes import service as saved_routes

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
FALLBACK_NOTICE = {"code": "EXPLANATIONS_UNAVAILABLE", "day": None, "position": None}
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
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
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
    assert "28.9768" not in sent
    assert traveler.email not in sent
    assert set(candidate_ids(messages)) == set(museums)
    # #189: the visitor type, the budget amount, the places' coordinates and the distances to
    # the accommodation stay out; the fee for the traveler, the area and the entry budget
    # (15,000 - 3 * 2,500 mid-range estimates) are sent.
    assert "foreign" not in sent
    assert "15000" not in sent
    assert "41.01" not in sent  # insert_place puts every place at latitude 41.01
    assert "distance" not in sent
    for sent_candidate in prompt_data(messages)["candidates"]:
        assert {"area", "fee_try"} <= set(sent_candidate)
    assert "within 7500 TL" in messages[0]["content"]


@pytest.mark.usefixtures("museums")
@pytest.mark.parametrize(
    ("language", "name"),
    [pytest.param(None, "English", id="default"), pytest.param("tr", "Turkish", id="turkish")],
)
def test_the_explanations_are_asked_for_in_the_travelers_language(
    app: FastAPI, api_client: TestClient, headers: dict[str, str], language: str | None, name: str
) -> None:
    """CR-05 (#202), FR-24: only the explanation rule names the language; it is not sent as data
    and not stored with the route."""
    llm = ScriptedLLM(route_from_prompt(per_day=2))
    use_llm(app, llm)

    response = plan(api_client, headers, **({} if language is None else {"language": language}))

    assert response.status_code == 201
    [(_, messages)] = llm.calls
    assert f"write an explanation in {name} of at most" in messages[0]["content"]
    assert "language" not in messages[1]["content"]
    assert "language" not in response.json()["trip"]


def test_another_language_gets_422_without_an_llm_call(
    app: FastAPI, api_client: TestClient, headers: dict[str, str]
) -> None:
    llm = ScriptedLLM(route_from_prompt(per_day=2))
    use_llm(app, llm)

    response = plan(api_client, headers, language="de")

    assert response.status_code == 422
    assert llm.calls == []


@pytest.mark.usefixtures("museums")
def test_the_route_keeps_the_validation_warnings(
    app: FastAPI, api_client: TestClient, headers: dict[str, str]
) -> None:
    # The checks run and the findings the repair cannot remove stay on the route as warnings.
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


def test_one_place_more_than_days_is_enough_too(
    app: FastAPI, api_client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    """FR-22: the point next to the limit; 2 places for 3 days get 422 above."""
    insert_places(db_session, 4, "market")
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
def test_the_5th_generation_of_a_day_is_the_last(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    """FR-29: three points around the limit, the 4th, 5th and 6th generation."""
    set_counts(db_session, traveler, TODAY, 3)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    answers = [plan(api_client, headers).status_code for _ in range(3)]

    assert answers == [201, 201, 429]
    assert counts(db_session, traveler) == (TODAY, 5, 0)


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


# --- B2: without a usable answer, Rotala's own route (FR-26, Q-74, Q-75) -----------------------


@pytest.mark.usefixtures("museums")
@pytest.mark.parametrize(
    ("steps", "calls"),
    [
        (("not json",), 3),  # invalid_output: three invalid answers (FR-25)
        ((timed_out(MAIN),), 3),  # no_provider: every model of the chain failed (FR-26)
    ],
    ids=["invalid_output", "no_provider"],
)
def test_without_a_usable_answer_rotala_stores_its_own_route_without_explanations(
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

    assert response.status_code == 201
    body = response.json()
    assert len(llm.calls) == calls
    assert [day["day_number"] for day in body["route"]["days"]] == [1, 2, 3]
    visits = [s for d in body["route"]["days"] for s in d["stops"] if s["kind"] == "visit"]
    assert visits
    assert all(stop["explanation"] is None for stop in visits)  # Q-78
    assert body["route"]["warnings"][-1] == FALLBACK_NOTICE
    route = db_session.get(Route, uuid.UUID(body["id"]))
    assert route is not None
    assert {"code": "EXPLANATIONS_UNAVAILABLE"} in route.warnings  # shown again when opened
    assert counts(db_session, traveler) == (TODAY, 1, 0)
    rows = call_rows(db_session, last_call_id)
    assert len(rows) == calls
    assert {row.route_id for row in rows} == {route.id}  # failed calls are linked too (FR-28)


@pytest.mark.usefixtures("museums")
def test_a_usable_answer_has_no_fallback_notice(
    app: FastAPI, api_client: TestClient, headers: dict[str, str]
) -> None:
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=2)))

    response = plan(api_client, headers)

    assert response.status_code == 201
    codes = {warning["code"] for warning in response.json()["route"]["warnings"]}
    assert "EXPLANATIONS_UNAVAILABLE" not in codes


# --- B2: the repair (FR-38 to FR-40, Q-78) -----------------------------------------------------


def test_a_day_that_does_not_fit_is_repaired(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
) -> None:
    # 8 visits of 5 hours on day 2 end after 48:00 (FR-36); the repaired route can be built.
    ids = insert_places(db_session, 9, "museum", visit_minutes=300)
    use_llm(app, ScriptedLLM(answer(ids[:1], ids[1:9])))

    response = plan(api_client, headers, day_count=2)

    assert response.status_code == 201
    days = response.json()["route"]["days"]
    assert all(1 <= sum(s["kind"] == "visit" for s in day["stops"]) <= 13 for day in days)
    codes = {warning["code"] for warning in response.json()["route"]["warnings"]}
    assert "DAY_DOES_NOT_FIT" not in codes
    assert "EXPLANATIONS_UNAVAILABLE" not in codes  # repaired, not replaced by the own route
    assert routes_of(db_session, traveler) == 1


def test_a_moved_visit_keeps_its_explanation_and_an_added_one_has_none(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Q-78: the repair moves place a to day 2 and replaces place b with the unused place c.
    a, b, c, d = insert_places(db_session, 4, "museum")
    use_llm(app, ScriptedLLM(answer([a, b], [d], explanation=lambda p: f"Why {p}.")))

    real_repair = checked_route.repair_route

    def repaired(visits: Any, data: Any, rules: Any, **kwargs: Any) -> Any:
        return real_repair([[c], [d, a]], data, rules, **kwargs)

    monkeypatch.setattr(checked_route, "repair_route", repaired)

    response = plan(api_client, headers, day_count=2)

    assert response.status_code == 201
    explanations = {
        s["place_id"]: s["explanation"]
        for day in response.json()["route"]["days"]
        for s in day["stops"]
        if s["kind"] == "visit"
    }
    assert explanations == {a: f"Why {a}.", d: f"Why {d}.", c: None}


def test_an_llm_answer_with_a_day_that_still_does_not_fit_gets_rotalas_own_route(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    last_call_id: int,
) -> None:
    # Q-87: 13 visits of 5 hours on day 2 end after 48:00 (FR-36) and no single repair step
    # helps, so the answer is not usable (FR-26): 201 with Rotala's own route, repaired the same
    # way, without explanations and with the route warning.
    ids = insert_places(db_session, 14, "museum", visit_minutes=300)
    use_llm(app, ScriptedLLM(answer(ids[:1], ids[1:14])))

    response = plan(api_client, headers, day_count=2)

    assert response.status_code == 201
    body = response.json()
    codes = [warning["code"] for warning in body["route"]["warnings"]]
    assert "DAY_DOES_NOT_FIT" not in codes
    assert body["route"]["warnings"][-1] == FALLBACK_NOTICE
    visits = [s for d in body["route"]["days"] for s in d["stops"] if s["kind"] == "visit"]
    assert visits
    assert all(stop["explanation"] is None for stop in visits)  # Q-78
    assert routes_of(db_session, traveler) == 1
    rows = call_rows(db_session, last_call_id)
    assert rows[0].purpose == "generate"
    assert all(row.route_id == uuid.UUID(body["id"]) for row in rows)


def test_a_day_of_the_own_route_that_still_does_not_fit_gets_503_and_a_warning_in_the_log(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(
        service,
        "repair_or_own_route",
        lambda *a, **k: checked_route.DayDoesNotFit(days=[2]),
    )
    insert_places(db_session, 4, "museum")
    use_llm(app, ScriptedLLM(route_from_prompt(per_day=1)))
    caplog.set_level(logging.WARNING, logger="app.generation.service")

    response = plan(api_client, headers, day_count=2)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert routes_of(db_session, traveler) == 0
    assert counts(db_session, traveler) == (TODAY, 1, 0)
    [record] = [r for r in caplog.records if r.name == "app.generation.service"]
    assert "day_does_not_fit" in record.getMessage()
    assert "day 2" in record.getMessage()
    assert "Rotala's own route" in record.getMessage()
    assert traveler.email not in record.getMessage()


@pytest.mark.usefixtures("museums")
def test_required_places_that_do_not_fit_never_give_a_500(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A trip request has no required places, so this cannot happen in generation; should it,
    # the answer is the readable 503, not a 500 (WBS-6.2 maps it to a 422 for edits).
    monkeypatch.setattr(
        service,
        "repair_or_own_route",
        lambda *a, **k: checked_route.RequiredPlacesDoNotFit(required=30, day_count=2),
    )
    use_llm(app, ScriptedLLM(route_from_prompt()))

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert routes_of(db_session, traveler) == 0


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
def test_the_llm_calls_end_repair_seconds_before_the_repair(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Q-77: the LLM calls end REPAIR_SECONDS before the repair, which ends 25 s after the request
    # started (BR-12), so the repair always has time, also when every model hangs.
    started: list[float] = []
    deadlines: list[float] = []
    repair_deadlines: list[float] = []
    real_generate_route, real_llm_route = service.generate_route, service.generate_llm_route
    real_step = service.repair_or_own_route

    def spy_route(*args: Any, **kwargs: Any) -> Any:
        started.append(kwargs["started"])
        return real_generate_route(*args, **kwargs)

    def spy_llm(*args: Any, deadline: float, **kwargs: Any) -> Any:
        deadlines.append(deadline)
        return real_llm_route(*args, deadline=deadline, **kwargs)

    def spy_step(*args: Any, deadline: float, **kwargs: Any) -> Any:
        repair_deadlines.append(deadline)
        return real_step(*args, deadline=deadline, **kwargs)

    monkeypatch.setattr(routes_module, "generate_route", spy_route)
    monkeypatch.setattr(service, "generate_llm_route", spy_llm)
    monkeypatch.setattr(service, "repair_or_own_route", spy_step)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201
    assert REPAIR_SECONDS == 3.0
    assert repair_deadlines == [started[0] + GENERATION_SECONDS]
    assert deadlines == [repair_deadlines[0] - REPAIR_SECONDS]


@pytest.mark.parametrize(("repair_time", "closed"), [(True, False), (False, True)])
def test_when_every_model_timed_out_the_own_route_is_still_repaired(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    repair_time: bool,
    closed: bool,
) -> None:
    # Celil's review of #156: the models hang until the LLM's deadline and time out, so Rotala's
    # own route is built; its best place is closed on Mondays (own_route ignores hours). With the
    # REPAIR_SECONDS left, the repair moves or replaces it; with no time left (the control case),
    # the route is only checked once and keeps PLACE_CLOSED.
    monday = insert_place(db_session, "closed on Mondays", "museum", popularity=0.99)
    others = insert_places(db_session, 7, "museum")
    for place in [monday, *others]:
        db_session.execute(
            text("UPDATE places SET hours_status = 'osm' WHERE id = :p"), {"p": place}
        )
        db_session.execute(
            text(
                "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
                " SELECT :p, w, 0, 1440 FROM generate_series(0, 6) AS w"
                " WHERE CAST(:p AS integer) <> :m OR w <> 0"
            ),
            {"p": place, "m": monday},
        )
    llm_deadlines: list[float] = []
    real_llm_route, real_step = service.generate_llm_route, service.repair_or_own_route

    def spy_llm(*args: Any, deadline: float, **kwargs: Any) -> Any:
        llm_deadlines.append(deadline)
        return real_llm_route(*args, deadline=deadline, **kwargs)

    def after_the_llm(*args: Any, deadline: float, **kwargs: Any) -> Any:
        now = llm_deadlines[0] if repair_time else deadline  # the LLM used all of its time
        return real_step(*args, **{**kwargs, "deadline": deadline, "clock": lambda: now})

    monkeypatch.setattr(service, "generate_llm_route", spy_llm)
    monkeypatch.setattr(service, "repair_or_own_route", after_the_llm)
    use_llm(app, ScriptedLLM(timed_out(MAIN)))

    response = plan(api_client, headers)  # starts on Monday, 21 December

    assert response.status_code == 201
    body = response.json()
    assert body["route"]["warnings"][-1] == FALLBACK_NOTICE
    codes = {warning["code"] for warning in body["route"]["warnings"]}
    assert ("PLACE_CLOSED" in codes) is closed


@pytest.mark.usefixtures("museums")
@pytest.mark.parametrize("steps", [(route_from_prompt(),), ("not json",)], ids=["llm", "own"])
def test_the_repair_ends_at_the_same_deadline_on_the_same_clock(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    steps: tuple[Any, ...],
) -> None:
    # Q-77 (a): one deadline, GENERATION_SECONDS after the request started on time.monotonic(),
    # bounds the LLM calls and the whole repair, also for Rotala's own route (FR-26).
    started: list[float] = []
    repairs: list[dict[str, Any]] = []
    selected: list[list[int]] = []
    real_generate_route, real_repair = service.generate_route, checked_route.repair_route
    real_select = service.select_candidates

    def spy_select(*args: Any, **kwargs: Any) -> Any:
        candidates = real_select(*args, **kwargs)
        selected.append([candidate.id for candidate in candidates])
        return candidates

    def spy_route(*args: Any, **kwargs: Any) -> Any:
        started.append(kwargs["started"])
        return real_generate_route(*args, **kwargs)

    def spy_repair(*args: Any, **kwargs: Any) -> Any:
        repairs.append(kwargs)
        return real_repair(*args, **kwargs)

    monkeypatch.setattr(routes_module, "generate_route", spy_route)
    monkeypatch.setattr(checked_route, "repair_route", spy_repair)
    monkeypatch.setattr(service, "select_candidates", spy_select)
    use_llm(app, ScriptedLLM(*steps))

    assert plan(api_client, headers).status_code == 201
    [kwargs] = repairs
    [order] = selected
    assert len(set(order)) > 1
    assert kwargs["candidates"] == order  # best first, as selected (FR-22)
    assert kwargs["deadline"] == started[0] + GENERATION_SECONDS
    assert kwargs["clock"] is time.monotonic
    assert (callable(kwargs["correct"])) if callable(steps[0]) else (kwargs["correct"] is None)
    assert kwargs["required"] == set()  # a trip request has no required places


@pytest.mark.usefixtures("museums")
def test_when_the_llm_used_up_the_time_the_own_route_is_still_stored(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The deadline passes during the LLM calls (no_provider): Rotala's own route is checked once
    # and stored with its warnings (Q-77 (a), R-04).
    real_step = service.repair_or_own_route

    def after_the_deadline(*args: Any, deadline: float, **kwargs: Any) -> Any:
        return real_step(*args, **{**kwargs, "deadline": deadline, "clock": lambda: deadline + 1})

    monkeypatch.setattr(service, "repair_or_own_route", after_the_deadline)
    use_llm(app, ScriptedLLM(timed_out(MAIN)))

    response = plan(api_client, headers)

    assert response.status_code == 201
    assert response.json()["route"]["warnings"][-1] == FALLBACK_NOTICE
    assert routes_of(db_session, traveler) == 1


@pytest.mark.usefixtures("museums")
@pytest.mark.parametrize(
    "used", [GENERATION_SECONDS, GENERATION_SECONDS - REPAIR_SECONDS], ids=["all", "llm_time"]
)
def test_no_llm_call_and_no_count_when_the_time_ran_out_before_the_first_call(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    used: float,
) -> None:
    # Preparation (candidates, travel times) used up BR-12's 25 s, or the LLM's part of them
    # (all but REPAIR_SECONDS): the client would skip every model, so the generation must not be
    # counted (Celil's review of #129).
    real_generate_route = service.generate_route

    def started_long_ago(*args: Any, started: float, **kwargs: Any) -> Any:
        return real_generate_route(*args, started=started - used, **kwargs)

    monkeypatch.setattr(routes_module, "generate_route", started_long_ago)
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert llm.calls == []
    assert counts(db_session, traveler) == (None, 0, 0)
    assert routes_of(db_session, traveler) == 0


# --- FR-29 across midnight: the day is read when the count is added ---------------------------

# 23:59:58 and 00:00:05 in Istanbul, 18/19 December.
BEFORE_MIDNIGHT = datetime(2026, 12, 18, 20, 59, 58, tzinfo=UTC)
AFTER_MIDNIGHT = datetime(2026, 12, 18, 21, 0, 5, tzinfo=UTC)


def counted_after_midnight(
    monkeypatch: pytest.MonkeyPatch,
    set_clock: Callable[[datetime], None],
    meanwhile: Callable[[], None] = lambda: None,
) -> None:
    """The request starts at 23:59:58; the candidates are loaded by 00:00:05."""
    set_clock(BEFORE_MIDNIGHT)
    real_select = service.select_candidates

    def select_until_midnight(*args: Any, **kwargs: Any) -> Any:
        selected = real_select(*args, **kwargs)
        set_clock(AFTER_MIDNIGHT)
        meanwhile()
        return selected

    monkeypatch.setattr(service, "select_candidates", select_until_midnight)


@pytest.mark.usefixtures("museums")
def test_a_request_that_runs_past_midnight_counts_for_the_new_day(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    set_clock: Callable[[datetime], None],
) -> None:
    counted_after_midnight(monkeypatch, set_clock)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    assert plan(api_client, headers).status_code == 201

    assert counts(db_session, traveler) == (date(2026, 12, 19), 1, 0)


@pytest.mark.usefixtures("museums")
def test_a_request_that_runs_past_midnight_never_resets_the_new_days_count(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    set_clock: Callable[[datetime], None],
) -> None:
    # Other requests of the traveler used the new day's 5 generations at 00:00 first.
    counted_after_midnight(
        monkeypatch,
        set_clock,
        meanwhile=lambda: set_counts(db_session, traveler, date(2026, 12, 19), 5),
    )
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)

    response = plan(api_client, headers)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == str(24 * 3600 - 5)  # from 00:00:05
    assert llm.calls == []
    assert counts(db_session, traveler) == (date(2026, 12, 19), 5, 0)


# --- NFR-04: a database error anywhere gives a readable 503 and stores nothing ----------------


def broken_database(*args: Any, **kwargs: Any) -> Any:
    raise OperationalError("UPDATE users", {}, Exception("database is gone"))


def old_route(db_session: Session, user: User, days: int, title: str | None = None) -> uuid.UUID:
    """A draft of `user` (saved with `title`) last changed `days` days before NOW.

    `updated_at` is set when the row is inserted: a trigger sets it to now() on every UPDATE.
    """
    moment = NOW - timedelta(days=days)
    route = Route(
        user_id=user.id,
        status="saved" if title else "draft",
        title=title,
        start_date=date(2026, 12, 26),
        day_count=3,
        budget_try=Decimal("15000.00"),
        budget_level="mid_range",
        pace="relaxed",
        created_at=moment,
        updated_at=moment,
    )
    db_session.add(route)
    db_session.flush()
    return route.id


@pytest.mark.usefixtures("museums")
def test_a_database_error_when_counting_gives_a_readable_503(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_session.commit()  # the test's rows stay when the endpoint rolls back
    monkeypatch.setattr(service, "count_generation", broken_database)
    llm = ScriptedLLM(route_from_prompt())
    use_llm(app, llm)
    caplog.set_level(logging.WARNING, logger="app.generation.service")

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert llm.calls == []
    assert routes_of(db_session, traveler) == 0
    [record] = [r for r in caplog.records if r.name == "app.generation.service"]
    assert "OperationalError" in record.getMessage()
    assert "database is gone" not in record.getMessage()  # the error type only


@pytest.mark.usefixtures("museums")
def test_a_database_error_after_the_draft_is_flushed_stores_and_deletes_nothing(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expired = old_route(db_session, traveler, days=8)
    db_session.commit()  # the test's rows stay when the endpoint rolls back
    real_create_draft = service.create_draft

    def flushed_then_broken(*args: Any, **kwargs: Any) -> Any:
        real_create_draft(*args, **kwargs)  # deletes the expired draft and flushes the new one
        broken_database()

    monkeypatch.setattr(service, "create_draft", flushed_then_broken)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    response = plan(api_client, headers)

    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    db_session.expire_all()
    stored = db_session.scalars(select(Route.id).where(Route.user_id == traveler.id)).all()
    assert stored == [expired]  # no new draft; the expired one is still there (NFR-05)


def test_a_last_trip_day_past_the_calendar_gets_422_without_an_llm_call_or_a_count(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    last_call_id: int,
) -> None:
    # Q-80 (a): `TripRequest` refuses it on start_date, so the date never overflows in the
    # generation and the day's count is not spent.
    insert_places(db_session, 2, "museum")
    llm = ScriptedLLM(route_from_prompt(per_day=1))
    use_llm(app, llm)

    response = plan(api_client, headers, start_date="9999-12-31", day_count=2)

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("start_date_too_late", ["body", "start_date"])
    assert llm.calls == []
    assert counts(db_session, traveler) == (None, 0, 0)
    assert routes_of(db_session, traveler) == 0
    assert call_rows(db_session, last_call_id) == []


@pytest.mark.usefixtures("museums")
def test_a_date_overflow_inside_the_generation_still_gives_a_readable_503(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The trip's own dates cannot overflow any more (Q-80 (a)); the 503 stays as a safety net.
    raised: list[str] = []

    def overflowing(*args: Any, **kwargs: Any) -> Any:
        raised.append("OverflowError")
        raise OverflowError("date value out of range")

    db_session.commit()  # the test's rows stay when the endpoint rolls back
    monkeypatch.setattr(service, "create_draft", overflowing)
    use_llm(app, ScriptedLLM(route_from_prompt()))

    response = plan(api_client, headers)

    assert raised == ["OverflowError"]  # the 503 comes from the overflow, not an earlier stop
    assert response.status_code == 503
    assert response.json() == {"detail": UNAVAILABLE}
    assert routes_of(db_session, traveler) == 0


# --- FR-64: a generation deletes the drafts unchanged for 7 days --------------------------------


@pytest.mark.usefixtures("museums")
def test_a_generation_deletes_drafts_unchanged_for_7_days(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    make_user: Callable[..., Any],
) -> None:
    other = make_user(f"other-{uuid.uuid4().hex[:8]}@example.com")
    expired = old_route(db_session, traveler, days=8)
    others_expired = old_route(db_session, other, days=8)
    recent = old_route(db_session, traveler, days=6)
    saved = old_route(db_session, traveler, days=30, title="Old but saved")
    use_llm(app, ScriptedLLM(route_from_prompt()))

    response = plan(api_client, headers)

    assert response.status_code == 201
    db_session.expire_all()
    remaining = set(db_session.scalars(select(Route.id)).all())
    assert expired not in remaining
    assert others_expired not in remaining  # every traveler's drafts (BR-07)
    assert {recent, saved, uuid.UUID(response.json()["id"])} <= remaining
    assert timedelta(days=7) == saved_routes.DRAFT_LIFETIME


def test_the_generation_tests_never_reach_openrouteservice(app: FastAPI) -> None:
    assert app.state.settings.ors_api_key is None
