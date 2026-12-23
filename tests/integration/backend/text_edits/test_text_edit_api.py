"""POST /api/v1/routes/{route_id}/text-edits (WBS-6.2, #144; UC-05).

200 with a `status` (`applied`, `unchanged`, `clarification`, `rejected`), 404/409 before any LLM
call (FR-15, FR-63), 429 at the daily limit of text edits (FR-29), 503 when no provider answers
(UC-05 E2), the call log cannot be written (FR-28) or the database fails (NFR-04). The parser's
and the regeneration's LLM calls share three attempts (Q-88) and are linked to the route
(DatabaseSchema §3.4). The LLM is a script.
"""

import json
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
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
    prompt_data,
    rate_limited,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import PLACES, add_spec
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit
from tests.unit.backend.edit_cases import add, budget, changes, days, remove, walking, weight

from app.llm.call_log import DbCallRecorder
from app.models import LlmCall, Route, User
from app.text_edits import regenerate as regenerate_module
from app.text_edits import service as service_module

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
MAIN = "gemini/gemini-3.5-flash-lite"
SECOND = "groq/openai/gpt-oss-120b"
FALLBACK = "gemini/gemini-3.8-flash"
DINNER: dict[str, Any] = {"kind": "meal", "label": "Dinner", "cost_try": Decimal("500.00")}
KEYS = ("topkapi", "hagia_sophia", "galata", "spice_bazaar", "suleymaniye_mosque", "archaeology")


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(NOW)


@pytest.fixture
def app(api_app: FastAPI, db_session: Session) -> FastAPI:
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return {key: add_spec(db_session, PLACES[key]) for key in KEYS}


@pytest.fixture
def caner(make_user: Callable[..., Any]) -> User:
    return make_user("caner@example.com")


@pytest.fixture
def headers(caner: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(caner.id)}"}


@pytest.fixture
def route(db_session: Session, caner: User, places: dict[str, int]) -> Route:
    """Caner's 2-day route: Topkapı and Hagia Sophia, then Galata Tower and the Spice Bazaar."""
    return stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
    )


def stored(db: Session, user: User, day_visits: Sequence[Sequence[dict[str, Any]]]) -> Route:
    return store_route(
        db,
        user,
        [[*day, LUNCH, DINNER] for day in day_visits],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
    )


def edit(
    client: TestClient, route: Route, headers: dict[str, str], sentence: str, **extra: Any
) -> Any:
    body = {"version": route.version, "text": sentence, **extra}
    return client.post(f"/api/v1/routes/{route.id}/text-edits", json=body, headers=headers)


def parsed(*items: dict[str, Any]) -> str:
    return json.dumps(changes(*items))


def text_edits(db: Session, user: User) -> tuple[date | None, int]:
    row = db.execute(
        text("SELECT usage_day, text_edits FROM users WHERE id = :id"), {"id": user.id}
    ).one()
    return row.usage_day, row.text_edits


def version_of(db: Session, route: Route) -> int:
    return db.scalar(select(Route.version).where(Route.id == route.id).execution_options())


def linked_calls(db: Session, route: Route) -> list[LlmCall]:
    return list(db.scalars(select(LlmCall).where(LlmCall.route_id == route.id)).all())


def visited(body: dict[str, Any]) -> list[int]:
    return [
        stop["place_id"]
        for day in body["route"]["route"]["days"]
        for stop in day["stops"]
        if stop["place_id"] is not None
    ]


# --- applied -------------------------------------------------------------------------------------


def test_an_applied_edit_answers_the_next_version_with_its_changes(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    script = ScriptedLLM(parsed(budget(9000), remove("Galata Tower")))
    use_llm(app, script)
    before = route.version

    response = edit(api_client, route, headers, "Lower the budget to 9000 TL, remove Galata Tower")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "applied"
    assert body["route"]["version"] == before + 1
    assert body["route"]["trip"]["budget_try"] == "9000.00"
    assert places["galata"] not in visited(body)
    assert body["changes"] == [
        change("set_budget", budget_try="9000.00"),
        change("remove_place", place_id=places["galata"], place_name="Galata Kulesi"),
    ]
    assert body["notices"] == []
    assert version_of(db_session, route) == before + 1
    assert text_edits(db_session, caner) == (date(2026, 12, 18), 1)
    assert [c.purpose for c in linked_calls(db_session, route)] == ["edit_parse"]
    assert script.models == [MAIN]


def change(kind: str, **values: Any) -> dict[str, Any]:
    fields = (
        "budget_try",
        "day_count",
        "category",
        "weight",
        "minutes",
        "place_id",
        "place_name",
        "day",
        "other_day",
        "replaced_place_id",
        "replaced_place_name",
        "pace",
        "budget_level",
        "accommodation_when",
        "accommodation_enabled",
        "start_time",
        "end_time",
        "visitor_type",
        "start_date",
        "transport_mode",
        "transit_modes",
        "lunch_time",
        "dinner_time",
    )
    return {"type": kind, **dict.fromkeys(fields), **values}


def test_only_non_personal_route_context_and_places_reach_the_parser(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    """EditRouteContext (CR-16, NFR-15): structured route context and DB candidates reach the
    parser, never user email/ID or accommodation coordinates/name."""
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    edit(api_client, route, headers, "Set the budget to 9000 TL")

    data = json.loads(script.calls[0][1][-1]["content"])
    assert data["route"]["day_count"] == 2
    assert data["route"]["has_accommodation"] is False
    assert "caner@example.com" not in script.calls[0][1][-1]["content"]
    assert "accommodation_location" not in data["route"]
    assert "accommodation_name" not in data["route"]
    named = {(p["id"], p["name"], p["day"]) for p in data["route"]["places"]}
    assert (places["galata"], "Galata Kulesi", 2) in named
    assert (places["topkapi"], "Topkapı Sarayı", 1) in named


def test_more_days_regenerate_with_the_route_llm_and_link_every_call(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    def three_days(messages: list[dict[str, str]]) -> str:
        data = prompt_data(messages)
        required = data["trip"]["required_ids"]
        others = [c["id"] for c in data["candidates"] if c["id"] not in required]
        return answer(required[:2], required[2:], others[:1])

    script = ScriptedLLM(parsed(days(3)), three_days)
    use_llm(app, script)

    response = edit(api_client, route, headers, "Make the trip 3 days")

    body = response.json()
    assert body["status"] == "applied"
    assert body["route"]["trip"]["day_count"] == 3
    assert len(body["route"]["route"]["days"]) == 3
    assert body["changes"] == [change("set_day_count", day_count=3)]
    assert sorted(c.purpose for c in linked_calls(db_session, route)) == [
        "edit_parse",
        "generate",
    ]


def test_in_turkish_the_parser_and_the_regeneration_ask_for_turkish_texts(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
) -> None:
    """CR-05 (#202), FR-24, FR-49: the edit request's language reaches both prompts, never as
    data."""

    def three_days(messages: list[dict[str, str]]) -> str:
        data = prompt_data(messages)
        required = data["trip"]["required_ids"]
        others = [c["id"] for c in data["candidates"] if c["id"] not in required]
        return answer(required[:2], required[2:], others[:1])

    script = ScriptedLLM(parsed(days(3)), three_days)
    use_llm(app, script)

    response = edit(api_client, route, headers, "Gezi 3 gün olsun", language="tr")

    assert response.json()["status"] == "applied"
    [(_, parser), (_, regeneration)] = script.calls
    assert 'always in Turkish, addressing the traveler as "sen"' in parser[0]["content"]
    assert "write an explanation in Turkish of at most" in regeneration[0]["content"]
    assert all("language" not in m[1]["content"] for m in (parser, regeneration))


def test_a_question_of_the_parser_comes_in_the_travelers_language(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
) -> None:
    use_llm(app, ScriptedLLM(parsed(weight("museum", "less"))))

    response = edit(api_client, route, headers, "Daha az müze", language="tr")

    assert response.status_code == 200
    assert response.json() == {
        "status": "clarification",
        "reason": "category_level",
        "question": "Müzeler tamamen çıkarılsın mı?",
        "options": ["Evet", "Hayır"],
    }


def test_another_language_of_a_text_edit_gets_422_without_a_count(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = edit(api_client, route, headers, "Budget 9000", language="de")

    assert response.status_code == 422
    assert script.calls == []
    assert text_edits(db_session, caner) == (None, 0)


def test_the_regeneration_gets_only_the_attempts_the_parser_left(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
) -> None:
    """Q-88: two parser attempts leave one; an invalid route answer then means Rotala's own
    route, without a fourth call."""
    script = ScriptedLLM("not json", parsed(days(3)), "still not json", parsed(days(3)))
    use_llm(app, script)

    response = edit(api_client, route, headers, "Make the trip 3 days")

    assert response.json()["status"] == "applied"
    assert len(script.calls) == 3


def test_a_category_weight_of_0_on_an_interest_regenerates(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    def without_markets(messages: list[dict[str, str]]) -> str:
        required = prompt_data(messages)["trip"]["required_ids"]
        return answer(required[:2], required[2:])

    use_llm(app, ScriptedLLM(parsed(weight("market", "none")), without_markets))

    body = edit(api_client, route, headers, "No markets").json()

    assert body["status"] == "applied"
    assert places["spice_bazaar"] not in visited(body)
    assert body["changes"] == [change("set_category_weight", category="market", weight=0)]


# --- unchanged, clarification, rejected ----------------------------------------------------------


def test_an_edit_that_changes_nothing_says_why_and_keeps_the_version(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """Q-86: removing the only visit of a day changes nothing; the notice names the place."""
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"], "1500.00")], [visit(places["galata"], "950.00")]],
    )
    use_llm(app, ScriptedLLM(parsed(remove("Galata Tower"))))
    before = route.version

    response = edit(api_client, route, headers, "Remove Galata Tower")

    assert response.status_code == 200
    assert response.json() == {
        "status": "unchanged",
        "notices": [
            {
                "code": "last_visit_of_day",
                "place_id": places["galata"],
                "place_name": "Galata Kulesi",
                "day": 2,
                "category": None,
                "minutes": None,
                "amount_try": None,
                "at_least": None,
            }
        ],
        "reply": None,
    }
    assert version_of(db_session, route) == before
    assert text_edits(db_session, caner) == (date(2026, 12, 18), 1)


def test_a_parser_notice_comes_with_the_answer(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    """BR-13: "Remove the Süleymaniye Mosque" when it is not in the route changes nothing."""
    use_llm(app, ScriptedLLM(parsed(remove("Süleymaniye Mosque"))))

    body = edit(api_client, route, headers, "Remove the Süleymaniye Mosque").json()

    assert body["status"] == "unchanged"
    assert [(n["code"], n["place_name"]) for n in body["notices"]] == [
        ("place_not_in_route", "Süleymaniye Mosque")
    ]


def test_an_applied_edit_also_carries_the_parsers_notices(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    use_llm(app, ScriptedLLM(parsed(budget(9000), remove("Süleymaniye Mosque"))))

    body = edit(api_client, route, headers, "Set the budget to 9000 TL, remove Süleymaniye").json()

    assert body["status"] == "applied"
    assert body["changes"] == [change("set_budget", budget_try="9000.00")]
    assert [n["code"] for n in body["notices"]] == ["place_not_in_route"]


def test_an_addition_names_the_day_it_is_planned_on(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    use_llm(app, ScriptedLLM(parsed(add("Süleymaniye Mosque", day=2))))

    body = edit(api_client, route, headers, "Add the Süleymaniye Mosque to day 2").json()

    assert body["status"] == "applied"
    assert body["changes"] == [
        change(
            "add_place",
            place_id=places["suleymaniye_mosque"],
            place_name="Süleymaniye Camii",
            day=2,
        )
    ]


def test_a_walking_limit_is_a_change_of_the_summary(
    app: FastAPI, api_client: TestClient, headers: dict[str, str], route: Route
) -> None:
    use_llm(app, ScriptedLLM(parsed(walking(10))))

    body = edit(api_client, route, headers, "Walk at most 10 minutes").json()

    assert body["status"] == "applied"
    assert body["changes"] == [change("set_max_walking", minutes=10)]


def test_a_clarification_question_changes_nothing(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    route: Route,
) -> None:
    question = {
        "kind": "clarify",
        "question": "Which part of the trip?",
        "options": ["Day 1", "Day 2"],
    }
    use_llm(app, ScriptedLLM(json.dumps(question)))
    before = route.version

    response = edit(api_client, route, headers, "Make it shorter")

    assert response.json() == {
        "status": "clarification",
        "reason": "llm",
        "question": "Which part of the trip?",
        "options": ["Day 1", "Day 2"],
    }
    assert version_of(db_session, route) == before
    assert len(linked_calls(db_session, route)) == 1


def test_the_answer_to_a_question_is_sent_with_the_original_request(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
) -> None:
    """Q-62: the server keeps nothing between the two requests."""
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)
    clarification = {
        "original_request": "Make it cheaper",
        "question": "What should the new total budget be?",
    }

    body = edit(api_client, route, headers, "9000 TL", clarification=clarification).json()

    assert body["status"] == "applied"
    prompt = script.calls[0][1][-1]["content"]
    assert "Make it cheaper" in prompt
    assert "What should the new total budget be?" in prompt


def test_an_unsupported_request_lists_the_supported_changes(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    route: Route,
) -> None:
    use_llm(app, ScriptedLLM(json.dumps({"kind": "unsupported"})))
    before = route.version

    response = edit(api_client, route, headers, "Book me a hotel")

    assert response.json() == {
        "status": "rejected",
        "reason": "unsupported",
        "place_name": None,
        "supported_changes": [
            "set_budget",
            "set_category_weight",
            "set_max_walking",
            "set_day_count",
            "add_place",
            "remove_place",
            "move_place",
            "swap_days",
            "replace_place",
            "set_pace",
            "set_budget_level",
            "set_accommodation_stop",
            "set_day_hours",
            "set_visit_duration",
            "set_visitor_type",
            "set_start_date",
            "set_transit_modes",
            "set_meal_times",
        ],
    }
    assert version_of(db_session, route) == before


# --- refused before any LLM call ---------------------------------------------------------------


def test_another_version_gets_409_without_an_llm_call_or_a_count(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = api_client.post(
        f"/api/v1/routes/{route.id}/text-edits",
        json={"version": route.version + 1, "text": "Set the budget to 9000 TL"},
        headers=headers,
    )

    assert response.status_code == 409
    assert script.calls == []
    assert text_edits(db_session, caner) == (None, 0)


def test_another_travelers_route_gets_404(
    app: FastAPI,
    api_client: TestClient,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    route: Route,
) -> None:
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)
    other = make_user("elena@example.com")

    response = edit(
        api_client,
        route,
        {"Authorization": f"Bearer {issue_token(other.id)}"},
        "Set the budget to 9000 TL",
    )

    assert response.status_code == 404
    assert script.calls == []


def test_without_a_login_the_answer_is_401(api_client: TestClient, route: Route) -> None:
    assert edit(api_client, route, {}, "Set the budget to 9000 TL").status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"text": ""},
        {"text": "x" * 1001},
        {"text": "Set the budget to 9000 TL", "colour": "red"},
        {"text": "Set the budget to 9000 TL", "version": 0},
        {"text": "Set the budget to 9000 TL", "clarification": {"question": "?"}},
        {"text": "Set the budget\x00 to 9000 TL"},  # Deniz, #164: before the count
    ],
)
def test_an_invalid_body_gets_422_without_an_llm_call(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
    body: dict[str, Any],
) -> None:
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = api_client.post(
        f"/api/v1/routes/{route.id}/text-edits",
        json={"version": route.version, **body},
        headers=headers,
    )

    assert response.status_code == 422
    assert script.calls == []


def test_the_daily_limit_of_text_edits_gives_429_with_retry_after(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    db_session.execute(
        text("UPDATE users SET usage_day = :d, text_edits = 50 WHERE id = :id"),
        {"d": date(2026, 12, 18), "id": caner.id},
    )
    db_session.expire_all()
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = edit(api_client, route, headers, "Set the budget to 9000 TL")

    assert response.status_code == 429
    assert response.json() == {
        "detail": "You have used your 50 text edits today. You can edit by text again after "
        "midnight, Istanbul time. Manual editing is still available."
    }
    assert int(response.headers["Retry-After"]) == 12 * 3600  # 12:00 in Istanbul
    assert script.calls == []


def test_a_budget_below_the_estimates_is_applied_with_a_warning(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
) -> None:
    """UC-05 A5: 1,000 TL cover less than the meals and transport of two days (BR-05, BR-11)."""
    use_llm(app, ScriptedLLM(parsed(budget(1000))))

    body = edit(api_client, route, headers, "Lower the budget to 1000 TL").json()

    assert body["status"] == "applied"
    assert body["route"]["trip"]["budget_try"] == "1000.00"
    codes = {w["code"] for w in body["route"]["route"]["warnings"]}
    assert "BUDGET_BELOW_ESTIMATES" in codes


def test_the_50th_text_edit_of_a_day_is_the_last(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    """FR-29: three points around the limit, the 49th, 50th and 51st text edit."""
    db_session.execute(
        text("UPDATE users SET usage_day = :d, text_edits = 48 WHERE id = :id"),
        {"d": date(2026, 12, 18), "id": caner.id},
    )
    db_session.expire_all()
    use_llm(app, ScriptedLLM(parsed(budget(9000)), parsed(budget(9100))))

    answers = []
    for amount in (9000, 9100, 9200):
        answers.append(edit(api_client, route, headers, f"Set the budget to {amount} TL"))
        db_session.refresh(route)

    assert [a.status_code for a in answers] == [200, 200, 429]
    assert text_edits(db_session, caner) == (date(2026, 12, 18), 50)


def test_a_count_refused_after_the_early_check_gives_429_without_an_llm_call(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    route: Route,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another request of the traveler used the last text edit in between (FR-29)."""
    monkeypatch.setattr(service_module, "count_text_edit", lambda *_, **__: False)
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = edit(api_client, route, headers, "Set the budget to 9000 TL")

    assert response.status_code == 429
    assert script.calls == []


def test_generations_do_not_use_up_text_edits(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    db_session.execute(
        text("UPDATE users SET usage_day = :d, generations = 5 WHERE id = :id"),
        {"d": date(2026, 12, 18), "id": caner.id},
    )
    db_session.expire_all()
    use_llm(app, ScriptedLLM(parsed(budget(9000))))

    assert edit(api_client, route, headers, "Set the budget to 9000 TL").status_code == 200


# --- 503 -----------------------------------------------------------------------------------------


def test_no_provider_gives_503_and_changes_nothing(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
) -> None:
    """UC-05 E2: the count stays and the failed calls are logged with the route."""
    use_llm(app, ScriptedLLM(rate_limited(MAIN), rate_limited(SECOND), rate_limited(FALLBACK)))
    before = route.version

    response = edit(api_client, route, headers, "Set the budget to 9000 TL")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Text editing is not available right now. You can still edit the route by "
        "hand, or try again in a few minutes."
    }
    assert version_of(db_session, route) == before
    assert text_edits(db_session, caner) == (date(2026, 12, 18), 1)
    assert len(linked_calls(db_session, route)) == 3


def test_a_call_log_that_cannot_be_written_gives_a_readable_503(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    route: Route,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(self: DbCallRecorder, records: Any) -> None:
        raise OperationalError("INSERT INTO llm_calls", {}, Exception("database is gone"))

    monkeypatch.setattr(DbCallRecorder, "__call__", broken)
    db_session.commit()  # the route outlives the endpoint's rollback (the test's savepoint)
    use_llm(app, ScriptedLLM(parsed(budget(9000))))
    before = route.version

    response = edit(api_client, route, headers, "Set the budget to 9000 TL")

    assert response.status_code == 503
    assert version_of(db_session, route) == before


def test_a_database_error_while_storing_changes_nothing(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NFR-05: nothing of the edit is stored."""

    def broken(*_: Any, **__: Any) -> None:
        raise OperationalError("UPDATE routes", {}, Exception("database is gone"))

    monkeypatch.setattr(service_module, "store_edit", broken)
    db_session.commit()  # the route outlives the endpoint's rollback (the test's savepoint)
    use_llm(app, ScriptedLLM(parsed(budget(9000), remove("Galata Tower"))))
    before = route.version

    response = edit(api_client, route, headers, "Set the budget to 9000 TL, remove Galata Tower")

    assert response.status_code == 503
    assert version_of(db_session, route) == before
    count = db_session.scalar(
        select(func.count()).select_from(Route).where(Route.budget_try == Decimal("9000.00"))
    )
    assert count == 0


# --- Reviews of #164 (Deniz, Celil) ---------------------------------------------------------------


def test_a_place_already_in_the_route_is_named(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
) -> None:
    """Deniz on #164: the parser's notice carries only the id; the answer names the place."""
    use_llm(app, ScriptedLLM(parsed(add("Galata Tower", place_id=places["galata"]))))

    body = edit(api_client, route, headers, "Add Galata Tower").json()

    assert body["status"] == "unchanged"
    assert [(n["code"], n["place_id"], n["place_name"]) for n in body["notices"]] == [
        ("place_already_in_route", places["galata"], "Galata Kulesi")
    ]


def test_a_trip_that_would_end_after_9999_gives_503_not_500(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """Deniz on #164: "Make it 2 days" on a 1-day route of 31 Dec 9999 (as generation, NFR-04)."""
    route = store_route(
        db_session,
        caner,
        [[visit(places["topkapi"]), LUNCH, DINNER]],
        interests=("palace", "viewpoint"),
        start_date=date(9999, 12, 31),
    )
    db_session.commit()  # the route outlives the endpoint's rollback (the test's savepoint)
    use_llm(app, ScriptedLLM(parsed(days(2))))

    response = edit(api_client, route, headers, "Make it 2 days")

    assert response.status_code == 503
    assert version_of(db_session, route) == route.version


def test_no_time_left_before_the_parser_gives_503_without_a_count_or_an_llm_call(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    caner: User,
    headers: dict[str, str],
    route: Route,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Celil on #164: as generation, the time is checked before the count."""
    monkeypatch.setattr(service_module, "EDIT_PARSE_SECONDS", 0)
    script = ScriptedLLM(parsed(budget(9000)))
    use_llm(app, script)

    response = edit(api_client, route, headers, "Set the budget to 9000 TL")

    assert response.status_code == 503
    assert script.calls == []
    assert text_edits(db_session, caner) == (None, 0)


def test_an_addition_the_repair_moved_from_its_named_day_is_applied_with_a_notice(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    places: dict[str, int],
    route: Route,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Q-91 (PO, 15 Dec): the repair is replaced by one that moves the Archaeology Museums to
    day 1, although the traveler named day 3."""
    museums = places["archaeology"]
    real = regenerate_module.repair_or_own_route

    def moves_them(visits: Any, *args: Any, **kwargs: Any) -> Any:
        days_ = [[p for p in day if p != museums] for day in visits]
        days_[0].append(museums)
        return real(days_, *args, **kwargs)

    monkeypatch.setattr(regenerate_module, "repair_or_own_route", moves_them)

    def three_days(messages: list[dict[str, str]]) -> str:
        data = prompt_data(messages)
        ids = [c["id"] for c in data["candidates"]]
        return answer(ids[0:2], ids[2:4], ids[4:6])

    use_llm(app, ScriptedLLM(parsed(days(3), add("Archaeology Museums", day=3)), three_days))

    body = edit(api_client, route, headers, "Make it 3 days, Archaeology Museums on day 3").json()

    assert body["status"] == "applied"
    assert {
        "code": "place_moved_to_another_day",
        "place_id": museums,
        "place_name": PLACES["archaeology"].name,
        "day": 1,
        "category": None,
        "minutes": None,
        "amount_try": None,
        "at_least": None,
    } in body["notices"]
