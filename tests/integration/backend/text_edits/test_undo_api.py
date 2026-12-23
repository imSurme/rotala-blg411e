"""POST /api/v1/routes/{route_id}/text-edits/undo: takes back the last assistant edit (CR-16, #229).

One step. The whole plan of before the edit comes back with its planned costs (BR-01) as the next
version (BR-10). 409 when the route changed after the edit or there is nothing to undo (FR-63),
404 for another traveler's route (FR-15). No LLM call and no text edit of the day (FR-29).
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    prompt_data,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import PLACES, add_spec
from tests.integration.backend.saved_routes.route_data import visit
from tests.integration.backend.text_edits.test_smart_assistant_api import make_trip, send

from app.api.deps import ROUTE_CHANGED, ROUTE_NOT_FOUND
from app.models import LlmCall, Route, User
from app.text_edits import undo as undo_module

pytestmark = pytest.mark.integration

NOTHING_TO_UNDO = "There is no assistant edit to undo"
RETURN_TO_HOTEL = {"type": "set_accommodation_stop", "enabled": True, "when": "end"}
MIDDAY_BREAK = {**RETURN_TO_HOTEL, "when": "midday", "day": 1, "minutes": 60}
BUDGET = {"type": "set_budget", "amount_try": 20000}
SWAP = {"type": "swap_days", "day_a": 1, "day_b": 2}
STOPS = text(
    "SELECT day_number, position, kind, place_id, label, arrival_minute, departure_minute,"
    " travel_minutes_from_previous, travel_mode, cost_try, explanation"
    " FROM route_stops WHERE route_id = :id ORDER BY day_number, position"
)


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
    return make_user("undo@example.com")


@pytest.fixture
def headers(traveler: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(traveler.id)}"}


@pytest.fixture
def route(db_session: Session, traveler: User, places: dict[str, int]) -> Route:
    """Planned costs differ from today's fees (BR-01), and the visits have explanations."""
    return make_trip(
        db_session,
        traveler,
        [
            [
                visit(places["topkapi"], "1234.00", "The sultans' palace."),
                visit(places["hagia_sophia"], "0.00", "A world landmark."),
            ],
            [visit(places["galata"], "777.00", "The best view."), visit(places["spice_bazaar"])],
        ],
    )


class Chat:
    """The traveler's requests for one route, always with its stored version."""

    def __init__(self, app: FastAPI, client: TestClient, db: Session, route: Route, headers: Any):
        self.app, self.client, self.db, self.route, self.headers = app, client, db, route, headers
        self.url = f"/api/v1/routes/{route.id}"

    def edit(self, *changes: dict[str, Any], then: Any = None) -> dict[str, Any]:
        parsed = json.dumps({"kind": "changes", "changes": list(changes), "reply": "Tamam."})
        use_llm(self.app, ScriptedLLM(parsed, *([] if then is None else [then])))
        self.db.refresh(self.route)
        body = send(self.client, self.route, self.headers, "Bunu yap").json()
        assert body["status"] == "applied", body
        return body

    def undo(self, version: int | None = None, headers: Any = None) -> Any:
        if version is None:
            version = self.stored()["version"]
        return self.client.post(
            f"{self.url}/text-edits/undo",
            json={"version": version},
            headers=headers or self.headers,
        )

    def stored(self) -> dict[str, Any]:
        return self.client.get(self.url, headers=self.headers).json()

    def plan(self) -> dict[str, Any]:
        """Everything of the stored route that an undo brings back, rows included."""
        self.db.refresh(self.route)
        body = self.stored()
        return {
            "api": {k: v for k, v in body.items() if k not in ("version", "updated_at")},
            "constraints": self.route.constraints,
            "warnings": self.route.warnings,
            "admission_pricing": self.route.admission_pricing,
            "stops": [tuple(row) for row in self.db.execute(STOPS, {"id": self.route.id})],
        }


@pytest.fixture
def chat(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    route: Route,
    headers: dict[str, str],
) -> Chat:
    return Chat(app, api_client, db_session, route, headers)


def test_undo_brings_the_whole_plan_back_as_the_next_version(
    chat: Chat, db_session: Session, traveler: User
) -> None:
    chat.edit(RETURN_TO_HOTEL, MIDDAY_BREAK)  # the plan to come back has accommodation stops
    before = chat.plan()
    assert {stop[2] for stop in before["stops"]} == {"visit", "meal", "accommodation"}
    edited = chat.edit(
        {"type": "set_budget", "amount_try": 30000},
        {"type": "set_budget_level", "budget_level": "high"},
        {"type": "set_pace", "pace": "relaxed"},
        {"type": "set_visitor_type", "visitor_type": "citizen"},
        {"type": "set_start_date", "start_date": "2026-12-28"},
        {"type": "set_day_hours", "start_time": "10:00"},
        {"type": "remove_place", "place_name": "Mısır Çarşısı"},
        {"type": "set_accommodation_stop", "enabled": False, "when": "midday", "day": 1},
    )
    after = chat.plan()
    changed = {k for k, v in after["api"]["trip"].items() if v != before["api"]["trip"][k]}
    assert changed == {"budget_try", "budget_level", "pace", "visitor_type", "start_date"}
    assert after["stops"] != before["stops"]
    db_session.refresh(traveler)
    counted = traveler.text_edits
    calls = db_session.scalar(select(func.count()).select_from(LlmCall))

    response = chat.undo()

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == edited["route"]["version"] + 1  # BR-10
    assert chat.plan() == before
    assert {k: v for k, v in body.items() if k not in ("version", "updated_at")} == before["api"]
    # FR-29: not a text edit, and no LLM call.
    db_session.refresh(traveler)
    assert traveler.text_edits == counted
    assert db_session.scalar(select(func.count()).select_from(LlmCall)) == calls


def test_undo_brings_back_removed_days_and_interests(chat: Chat, db_session: Session) -> None:
    original = chat.plan()
    chat.edit({"type": "set_day_count", "days": 1})
    assert chat.stored()["trip"]["day_count"] == 1
    assert chat.undo().status_code == 200
    assert chat.plan() == original

    def without_markets(messages: list[dict[str, str]]) -> str:
        required = prompt_data(messages)["trip"]["required_ids"]
        return answer(required[:2], required[2:])

    chat.edit(
        {"type": "set_category_weight", "category": "market", "level": "none"},
        then=without_markets,
    )
    assert chat.stored()["preferences"]["category_weights"] == {"market": 0}
    assert chat.undo().status_code == 200
    assert chat.plan() == original


def test_only_the_last_edit_can_be_undone_and_only_once(chat: Chat) -> None:
    chat.edit(BUDGET)
    after_first = chat.plan()
    chat.edit(SWAP)

    assert chat.undo().status_code == 200
    assert chat.plan() == after_first
    again = chat.undo()

    assert (again.status_code, again.json()) == (409, {"detail": NOTHING_TO_UNDO})
    assert chat.plan() == after_first


def test_a_route_without_an_assistant_edit_has_nothing_to_undo(chat: Chat) -> None:
    before = chat.stored()

    response = chat.undo()

    assert (response.status_code, response.json()) == (409, {"detail": NOTHING_TO_UNDO})
    assert chat.stored() == before


@pytest.mark.parametrize("how", ["manual", "title"])
def test_another_change_after_the_edit_prevents_the_undo(
    chat: Chat, places: dict[str, int], how: str
) -> None:
    """FR-63: the undo would silently drop the later change."""
    edited = chat.edit(BUDGET)["route"]["version"]
    if how == "manual":
        changed = chat.client.delete(
            f"{chat.url}/visits/{places['spice_bazaar']}?version={edited}", headers=chat.headers
        )
    else:
        changed = chat.client.patch(
            chat.url, json={"version": edited, "title": "My trip"}, headers=chat.headers
        )
    assert changed.status_code == 200
    before = chat.stored()

    old_version = chat.undo(edited)
    new_version = chat.undo()

    assert (old_version.status_code, old_version.json()) == (409, {"detail": ROUTE_CHANGED})
    assert (new_version.status_code, new_version.json()) == (409, {"detail": NOTHING_TO_UNDO})
    assert chat.stored() == before


@pytest.mark.parametrize("where", ["extra", "missing", "stop"])
def test_a_plan_kept_in_an_older_shape_cannot_be_undone(
    chat: Chat, db_session: Session, where: str
) -> None:
    """NFR-04: a release that changes the kept shape answers 409, not an unhandled error."""
    chat.edit(BUDGET)
    kept = json.loads(json.dumps(chat.route.undo_snapshot))
    if where == "extra":
        kept["old_field"] = 1
    elif where == "stop":
        del kept["plan"]["days"][0]["stops"][0]["arrival_minute"]
    else:
        del kept["pace"]
    db_session.execute(
        text("UPDATE routes SET undo_snapshot = CAST(:kept AS jsonb) WHERE id = :id"),
        {"kept": json.dumps(kept), "id": chat.route.id},
    )
    before, version = chat.plan(), chat.stored()["version"]

    response = chat.undo()

    assert (response.status_code, response.json()) == (409, {"detail": NOTHING_TO_UNDO})
    assert chat.plan() == before
    assert chat.stored()["version"] == version


def test_a_question_after_the_edit_does_not_prevent_the_undo(chat: Chat, app: FastAPI) -> None:
    before = chat.plan()
    chat.edit(BUDGET)
    use_llm(app, ScriptedLLM(json.dumps({"kind": "reply", "reply": "Rica ederim."})))
    chat.db.refresh(chat.route)
    asked = send(chat.client, chat.route, chat.headers, "Teşekkürler")
    assert asked.json()["status"] == "reply"

    assert chat.undo().status_code == 200
    assert chat.plan() == before


def test_a_saved_route_stays_saved_under_its_title(chat: Chat) -> None:
    chat.client.patch(
        chat.url,
        json={"version": chat.stored()["version"], "title": "My trip"},
        headers=chat.headers,
    )
    chat.edit(BUDGET)

    body = chat.undo().json()

    assert (body["status"], body["title"]) == ("saved", "My trip")
    assert body["trip"]["budget_try"] == "15000.00"


def test_another_travelers_route_is_not_found(
    chat: Chat, make_user: Callable[..., Any], issue_token: Callable[..., str]
) -> None:
    """FR-15: 404 whatever the version, so a 409 never reveals the route."""
    chat.edit(BUDGET)
    before = chat.stored()
    other = {"Authorization": f"Bearer {issue_token(make_user('other@example.com').id)}"}

    for version in (before["version"], 999):
        response = chat.undo(version, headers=other)
        assert (response.status_code, response.json()) == (404, {"detail": ROUTE_NOT_FOUND})
    assert chat.stored() == before


@pytest.mark.parametrize("body", [{}, {"version": 0}, {"version": "1"}, {"version": 1, "x": 1}])
def test_an_invalid_body_gets_422(chat: Chat, body: dict[str, Any]) -> None:
    response = chat.client.post(f"{chat.url}/text-edits/undo", json=body, headers=chat.headers)

    assert response.status_code == 422


def test_the_kept_plan_has_no_accommodation_position_or_name(
    chat: Chat, db_session: Session, route: Route
) -> None:
    """NFR-15: the accommodation never changes, so it is not copied."""
    chat.edit(RETURN_TO_HOTEL)
    chat.edit(BUDGET)

    kept = db_session.scalar(
        text("SELECT undo_snapshot::text FROM routes WHERE id = :id"), {"id": route.id}
    )

    assert '"accommodation"' in kept  # the stop itself
    assert "Secret Sultanahmet Hotel" not in kept
    assert "28.97" not in kept
    assert "41.00" not in kept


def test_an_undo_or_a_manual_edit_leaves_no_kept_plan(
    chat: Chat, db_session: Session, route: Route, places: dict[str, int]
) -> None:
    kept = text("SELECT undo_snapshot IS NOT NULL FROM routes WHERE id = :id")
    chat.edit(BUDGET)
    assert db_session.scalar(kept, {"id": route.id}) is True
    chat.undo()
    assert db_session.scalar(kept, {"id": route.id}) is False

    version = chat.edit(BUDGET)["route"]["version"]
    chat.client.delete(
        f"{chat.url}/visits/{places['spice_bazaar']}?version={version}", headers=chat.headers
    )
    assert db_session.scalar(kept, {"id": route.id}) is False


def test_the_answer_is_built_before_the_only_commit(
    chat: Chat, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NFR-05: one commit, after the answer; a failure before it would leave the route as it was."""
    chat.edit(BUDGET)
    steps: list[str] = []
    build, commit = undo_module.stored_route, db_session.commit
    monkeypatch.setattr(
        undo_module, "stored_route", lambda *args: (steps.append("answer"), build(*args))[1]
    )
    monkeypatch.setattr(db_session, "commit", lambda: (steps.append("commit"), commit())[1])

    assert chat.undo().status_code == 200
    assert steps == ["answer", "commit"]
