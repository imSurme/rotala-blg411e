"""Acceptance test: the @FR-79 scenario of trip_request.feature (CR-19, #274).

The LLM is scripted and leaves the chosen place out, so the route keeps it without its help. The
form is tested in tests/unit/frontend/tripPlaces.test.tsx.
"""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    insert_place,
    insert_places,
    prompt_data,
    share_sessions,
    use_llm,
)

from app.models import Route

pytestmark = pytest.mark.integration


def test_SC01_a_place_found_by_name_is_part_of_the_new_trip(
    api_app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> None:
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))
    share_sessions(api_app, db_session)
    insert_places(db_session, 6, "museum")
    market = insert_place(db_session, "Kapalıçarşı", "market")

    def without_the_market(messages: list[dict[str, str]]) -> str:
        ids = [c["id"] for c in prompt_data(messages)["candidates"] if c["id"] != market]
        days = [
            {"day_number": n, "stops": [{"place_id": ids[n], "explanation": "Yes."}]}
            for n in (1, 2)
        ]
        return json.dumps({"days": days})

    use_llm(api_app, ScriptedLLM(without_the_market))

    # Given Caner has no route yet
    caner = make_user("caner@example.com")
    headers = {"Authorization": f"Bearer {issue_token(caner.id)}"}
    # And he chose museums as his only interest
    trip = {
        "start_date": "2026-12-26",  # a Saturday: the market is closed on Sunday
        "day_count": 2,
        "budget_try": "15000.00",
        "budget_level": "mid_range",
        "pace": "relaxed",
        "interests": ["museum"],
    }

    # When he searches for "kapalicarsi" in the trip form and adds "Kapalıçarşı"
    found = api_client.get(
        "/api/v1/places/search", params={"q": "kapalicarsi"}, headers=headers
    ).json()["places"]
    assert [place["name"] for place in found] == ["Kapalıçarşı"]
    # And he submits the form
    response = api_client.post(
        "/api/v1/routes", json={**trip, "required_place_ids": [found[0]["id"]]}, headers=headers
    )

    # Then the new route visits "Kapalıçarşı"
    assert response.status_code == 201, response.text
    stops = [stop for day in response.json()["route"]["days"] for stop in day["stops"]]
    assert market in [stop["place_id"] for stop in stops]
    # And "Kapalıçarşı" is a required place of the route
    route = db_session.get(Route, uuid.UUID(response.json()["id"]))
    assert route is not None
    assert route.constraints["required_place_ids"] == [market]
