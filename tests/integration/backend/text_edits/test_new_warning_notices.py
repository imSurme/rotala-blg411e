"""An applied edit names the warnings it caused, by code, never by the LLM (CR-16, #229).

FR-42, FR-48: the assistant's reply is written before the change is applied, so the stored
warnings before and after the edit are compared. Only new ones become notices: a budget now
exceeded (by how much), a day now too long or ending too late, a place now closed.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import ScriptedLLM, share_sessions, use_llm
from tests.integration.backend.manual_edits.edit_data import PLACES, add_spec
from tests.integration.backend.saved_routes.route_data import visit
from tests.integration.backend.text_edits.test_smart_assistant_api import make_trip, send

from app.models import Route, User

pytestmark = pytest.mark.integration

NEW_WARNING_CODES = {"budget_exceeded", "day_overloaded", "day_window_exceeded", "place_closed"}
Edit = Callable[..., dict[str, Any]]


@pytest.fixture(autouse=True)
def _today(set_clock: Callable[[datetime], None]) -> None:
    set_clock(datetime(2026, 12, 19, 10, 0, tzinfo=UTC))


@pytest.fixture
def app(api_app: FastAPI, db_session: Session) -> FastAPI:
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    keys = ("topkapi", "hagia_sophia", "galata", "spice_bazaar", "archaeology")
    return {key: add_spec(db_session, PLACES[key]) for key in keys}


@pytest.fixture
def traveler(make_user: Callable[..., Any]) -> User:
    return make_user("warned@example.com")


@pytest.fixture
def route(db_session: Session, traveler: User, places: dict[str, int]) -> Route:
    """Topkapı and Hagia Sophia, then Galata Tower and the Spice Bazaar; normal pace."""
    return make_trip(
        db_session,
        traveler,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
    )


@pytest.fixture
def apply(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    issue_token: Callable[..., str],
    route: Route,
) -> Edit:
    headers = {"Authorization": f"Bearer {issue_token(traveler.id)}"}

    def edit(*changes: dict[str, Any], message: str = "Bunu yap", **extra: Any) -> dict[str, Any]:
        answer = {"kind": "changes", "changes": list(changes), "reply": "Tamam, uyguladım."}
        use_llm(app, ScriptedLLM(json.dumps(answer)))
        db_session.refresh(route)
        body = send(api_client, route, headers, message, **extra).json()
        assert body["status"] == "applied", body
        return body

    return edit


def new_warnings(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The notices of new warnings, without their empty fields."""
    return [
        {key: value for key, value in notice.items() if value is not None}
        for notice in body["notices"]
        if notice["code"] in NEW_WARNING_CODES
    ]


def set_budget(db: Session, route: Route, amount: str) -> None:
    db.execute(
        text("UPDATE routes SET budget_try = :b WHERE id = :id"), {"b": amount, "id": route.id}
    )


def duration(place_name: str, minutes: int) -> dict[str, Any]:
    return {"type": "set_visit_duration", "place_name": place_name, "minutes": minutes}


REPLACE_HAGIA_SOPHIA = {
    "type": "replace_place",
    "remove_place_name": "Ayasofya-i Kebir Cami-i Şerifi",
    "add_place_name": "İstanbul Arkeoloji Müzeleri",
}


def test_a_budget_exceeded_by_the_edit_says_by_how_much_and_only_once(
    db_session: Session, route: Route, apply: Edit
) -> None:
    # Visits 2,450 + meals 4,000 + transport 1,000 = 7,450; the museum adds 600.
    set_budget(db_session, route, "7500.00")

    first = apply(REPLACE_HAGIA_SOPHIA)

    assert first["route"]["route"]["total_cost_try"] == "8050.00"
    assert new_warnings(first) == [
        {"code": "budget_exceeded", "amount_try": "550.00", "at_least": False}
    ]
    assert first["reply"] == "Tamam, uyguladım."

    # Still above the budget: the page shows it, the chat does not repeat it.
    second = apply({"type": "swap_days", "day_a": 1, "day_b": 2})
    assert "BUDGET_EXCEEDED" in {w["code"] for w in second["route"]["route"]["warnings"]}
    assert new_warnings(second) == []


def test_the_amount_is_a_lower_bound_while_a_fee_is_unknown(
    db_session: Session, route: Route, places: dict[str, int], apply: Edit
) -> None:
    """FR-35: the known costs alone exceed the budget."""
    db_session.execute(
        text("UPDATE route_stops SET cost_try = NULL WHERE place_id = :p"),
        {"p": places["spice_bazaar"]},
    )
    set_budget(db_session, route, "7500.00")

    body = apply(REPLACE_HAGIA_SOPHIA)

    assert new_warnings(body) == [
        {"code": "budget_exceeded", "amount_try": "550.00", "at_least": True}
    ]


def test_a_day_that_becomes_too_long_is_named_and_a_swapped_day_is_not_new(apply: Edit) -> None:
    first = apply(duration("Topkapı Sarayı", 360), duration("Ayasofya-i Kebir Cami-i Şerifi", 90))
    assert {"code": "day_overloaded", "day": 1} in new_warnings(first)

    # The same long day is now day 2: nothing new.
    swapped = apply({"type": "swap_days", "day_a": 1, "day_b": 2})
    assert {"code": "DAY_OVERLOADED", "day": 2} in [
        {k: v for k, v in w.items() if v is not None} for w in swapped["route"]["route"]["warnings"]
    ]
    assert "day_overloaded" not in {n["code"] for n in new_warnings(swapped)}


def test_a_day_that_now_ends_too_late_is_named(apply: Edit) -> None:
    body = apply({"type": "set_day_hours", "day": 2, "end_time": "15:00"})

    assert new_warnings(body) == [{"code": "day_window_exceeded", "day": 2}]


def test_a_place_that_is_now_closed_is_named(
    db_session: Session, route: Route, places: dict[str, int], apply: Edit
) -> None:
    db_session.execute(
        text(
            "UPDATE place_opening_hours SET closes_minute = 870, last_entry_minute = NULL"
            " WHERE place_id = :p"
        ),
        {"p": places["topkapi"]},
    )
    late = {"type": "set_day_hours", "day": 1, "start_time": "14:00"}
    answer = {"original_request": "1. güne 14:00'te başla", "question": "Yine de uygulayayım mı?"}

    # The traveler has confirmed the conflict, so the edit is applied.
    body = apply(late, message="Evet, yine de uygula", clarification=answer)

    closed = [n for n in new_warnings(body) if n["code"] == "place_closed"]
    assert closed == [
        {
            "code": "place_closed",
            "place_id": places["topkapi"],
            "place_name": "Topkapı Sarayı",
            "day": 1,
        }
    ]
    again = apply({"type": "set_max_walking", "minutes": 10})
    assert "place_closed" not in {n["code"] for n in new_warnings(again)}


def test_an_edit_without_new_warnings_adds_no_notice(apply: Edit) -> None:
    assert new_warnings(apply({"type": "swap_days", "day_a": 1, "day_b": 2})) == []
