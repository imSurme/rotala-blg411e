"""Safeguards of the smart assistant found in the review of PR #230
(CR-16; FR-45, FR-49, BR-12, NFR-15, Q-88, Q-94).

- A schedule-conflict question is confirmed only by its own "apply anyway" option and cancelled by
  its "Cancel" option; neither decision rests on the LLM's reading of the answer.
- No leg that starts at the accommodation reaches the LLM (Q-94: no distances to it).
- A `lookup_area` hop shares the text edit's three LLM attempts (BR-12, Q-88).
"""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import ScriptedLLM, use_llm
from tests.integration.backend.saved_routes.route_data import visit
from tests.integration.backend.text_edits import test_smart_assistant_api as smart
from tests.integration.backend.text_edits.test_smart_assistant_api import make_trip, send

from app.models import Place, Route, User

pytestmark = pytest.mark.integration

# The smart assistant API tests' fixtures: the same offline settings, clock, users and places.
_today = smart._today
api_settings = smart.api_settings
app = smart.app
headers = smart.headers
places = smart.places
traveler = smart.traveler

LATE_START = json.dumps(
    {"kind": "changes", "changes": [{"type": "set_day_hours", "start_time": "14:00"}]}
)


def _route(db: Session, user: User, places: dict[str, int]) -> Route:
    return make_trip(
        db,
        user,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
    )


def _close_topkapi_at_14_30(db: Session, places: dict[str, int], route: Route) -> int:
    """A 14:00 day start then leaves no time for Topkapı: the edit creates a closed stop."""
    db.execute(
        text(
            "UPDATE place_opening_hours SET closes_minute = 870, last_entry_minute = NULL "
            "WHERE place_id = :pid"
        ),
        {"pid": places["topkapi"]},
    )
    db.flush()
    db.refresh(route)
    return route.version


def _text_edits_used(db: Session, user: User) -> int:
    db.refresh(user)
    return user.text_edits


def test_an_answer_to_another_question_does_not_confirm_a_schedule_conflict(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """An answer to an earlier, unrelated question is not a confirmation: the new conflict is
    still asked about before anything is stored."""
    route = _route(db_session, traveler, places)
    version = _close_topkapi_at_14_30(db_session, places, route)
    use_llm(app, ScriptedLLM(LATE_START))

    response = send(
        api_client,
        route,
        headers,
        "14:00",
        clarification={
            "original_request": "Günün başlangıç saatini değiştir",
            "question": "Gün kaçta başlasın?",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "clarification"
    assert body["reason"] == "schedule_conflict"
    db_session.refresh(route)
    assert route.version == version


def test_cancel_on_a_schedule_conflict_changes_nothing_without_an_llm_call(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """ "Vazgeç" keeps the route even if the LLM would re-emit the changes; it uses neither an LLM
    call nor one of the day's text edits (FR-29)."""
    route = _route(db_session, traveler, places)
    version = _close_topkapi_at_14_30(db_session, places, route)
    asking = ScriptedLLM(LATE_START)
    use_llm(app, asking)
    first = send(api_client, route, headers, "Güne 14:00'te başla")
    assert first.json()["reason"] == "schedule_conflict"
    assert "Vazgeç" in first.json()["options"]
    used = _text_edits_used(db_session, traveler)

    answering = ScriptedLLM(LATE_START)
    use_llm(app, answering)
    second = send(
        api_client,
        route,
        headers,
        "Vazgeç",
        clarification={
            "original_request": "Güne 14:00'te başla",
            "question": first.json()["question"],
        },
    )

    assert second.status_code == 200, second.text
    assert second.json()["status"] == "unchanged"
    assert answering.calls == []
    assert _text_edits_used(db_session, traveler) == used
    db_session.refresh(route)
    assert route.version == version


def test_the_apply_anyway_option_stores_the_conflicting_edit(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    route = _route(db_session, traveler, places)
    version = _close_topkapi_at_14_30(db_session, places, route)
    use_llm(app, ScriptedLLM(LATE_START))
    first = send(api_client, route, headers, "Start the day at 14:00", language="en")
    assert first.json()["reason"] == "schedule_conflict"
    assert "Yes, apply anyway" in first.json()["options"]

    second = send(
        api_client,
        route,
        headers,
        "Yes, apply anyway",
        clarification={
            "original_request": "Start the day at 14:00",
            "question": first.json()["question"],
        },
        language="en",
    )

    assert second.status_code == 200, second.text
    assert second.json()["status"] == "applied"
    db_session.refresh(route)
    assert route.version == version + 1


def test_no_leg_from_the_accommodation_reaches_the_llm(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """Q-94, NFR-15: after a rebuild each day's first visit holds its leg from the accommodation;
    the prompt keeps that visit's other data but not the leg."""
    route = _route(db_session, traveler, places)
    moved = api_client.post(
        f"/api/v1/routes/{route.id}/visits/{places['topkapi']}/move",
        json={"version": route.version, "direction": "down"},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    days = moved.json()["route"]["days"]
    first_ids = {day["stops"][0]["place_id"] for day in days}
    assert all(day["stops"][0]["travel_minutes_from_previous"] is not None for day in days)
    db_session.refresh(route)

    llm = ScriptedLLM(json.dumps({"kind": "reply", "reply": "Tamam."}))
    use_llm(app, llm)
    assert send(api_client, route, headers, "Planı özetler misin?").status_code == 200

    sent = json.loads(llm.calls[0][1][-1]["content"])["route"]["places"]
    for place in sent:
        if place["id"] in first_ids:
            assert "leg" not in place, place
            assert "time" in place
        else:
            assert "leg" in place, place


def test_a_warning_about_a_place_left_out_of_the_route_names_it(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """FR-41, NFR-27: a required place that is not in the timeline is in no other part of the
    route data, so without its name the assistant could only guess which place is meant."""
    route = _route(db_session, traveler, places)
    left_out = db_session.scalar(select(Place.name).where(Place.id == places["suleymaniye_mosque"]))
    db_session.execute(
        text("UPDATE routes SET warnings = CAST(:w AS jsonb) WHERE id = :id"),
        {
            "w": json.dumps(
                [
                    {"code": "REQUIRED_PLACE_CLOSED", "place_id": places["suleymaniye_mosque"]},
                    {"code": "HOURS_UNVERIFIED", "day": 1, "position": 2},
                    {"code": "BUDGET_INCOMPLETE"},
                ]
            ),
            "id": route.id,
        },
    )
    db_session.refresh(route)
    llm = ScriptedLLM(json.dumps({"kind": "reply", "reply": "Tamam."}))
    use_llm(app, llm)

    send(api_client, route, headers, "Neden uyarı var?")

    assert json.loads(llm.calls[0][1][-1]["content"])["route"]["warnings"] == [
        f"route: REQUIRED_PLACE_CLOSED ({left_out})",
        "day 1 stop 2: HOURS_UNVERIFIED",
        "route: BUDGET_INCOMPLETE",
    ]


def test_a_lookup_hop_shares_the_three_llm_attempts_of_a_text_edit(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
) -> None:
    """BR-12, Q-88: at most three LLM attempts per text edit, the `lookup_area` hop included."""
    route = _route(db_session, traveler, places)
    lookup = json.dumps(
        {"kind": "lookup_area", "area_name": "Atatürk Havalimanı", "lat": 40.9769, "lon": 28.8146}
    )
    llm = ScriptedLLM(lookup, "not json", "not json", "not json")
    use_llm(app, llm)

    response = send(api_client, route, headers, "Atatürk Havalimanı yakınında ne var?")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert len(llm.calls) == 3
