"""POST /api/v1/routes with a trip request (WBS-3.1, issue #41; FR-18, FR-19, NFR-12, NFR-15).

The login is replaced by a fixed user here; the real token check and the database are in
tests/acceptance/test_SC05_trip_request.py and tests/integration/backend/test_trip_request_api.py.
"""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.routes import routes as routes_module
from app.db.session import get_db

ROUTES = "/api/v1/routes"

VALID: dict[str, Any] = {
    "start_date": "2026-12-20",
    "day_count": 3,
    "budget_try": "6000.00",
    "budget_level": "mid_range",
    "pace": "normal",
    "visitor_type": "foreign",
    "interests": ["museum", "palace", "historic"],
    "accommodation": {"lat": 41.0369, "lon": 28.9850, "name": "Hotel in Taksim"},
}


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(datetime(2026, 12, 18, 9, 0, tzinfo=UTC))


@pytest.fixture
def logged_in(app: FastAPI) -> None:
    traveler = SimpleNamespace(id=uuid.uuid4(), role="traveler", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: traveler
    app.dependency_overrides[get_db] = lambda: None  # generation is replaced where it would run


@pytest.fixture
def generation(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Route generation replaced by a stand-in that records the trip and answers 503.

    Generation itself, with the database and a scripted LLM, is tested in
    tests/integration/backend/generation/ (WBS-4.4).
    """
    received: list[Any] = []

    def stand_in(db: Any, user: Any, trip: Any, **kwargs: Any) -> None:
        received.append(trip)
        raise HTTPException(status_code=503, detail="stand-in")

    monkeypatch.setattr(routes_module, "generate_route", stand_in)
    return received


@pytest.mark.usefixtures("logged_in")
def test_a_valid_request_is_passed_to_route_generation(
    client: TestClient, generation: list[Any]
) -> None:
    response = client.post(ROUTES, json=VALID)

    assert response.status_code == 503
    [trip] = generation
    assert (trip.day_count, trip.interests) == (3, ["museum", "palace", "historic"])
    assert trip.accommodation.name == "Hotel in Taksim"


@pytest.mark.usefixtures("logged_in")
def test_a_request_with_only_the_required_fields_is_passed_with_the_defaults(
    client: TestClient, generation: list[Any]
) -> None:
    body = {key: VALID[key] for key in VALID if key not in {"visitor_type", "accommodation"}}

    assert client.post(ROUTES, json=body).status_code == 503
    [trip] = generation
    assert (trip.visitor_type, trip.accommodation) == ("foreign", None)


@pytest.mark.usefixtures("logged_in")
def test_an_invalid_request_gets_422_with_one_error_per_field(client: TestClient) -> None:
    body = {**VALID, "start_date": "2026-12-17", "interests": []}

    response = client.post(ROUTES, json=body)

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "start_date_in_past",
                "loc": ["body", "start_date"],
                "msg": "The start date cannot be in the past",
            },
            {
                "type": "interests_empty",
                "loc": ["body", "interests"],
                "msg": "Choose at least one interest",
            },
        ]
    }


@pytest.mark.usefixtures("logged_in")
def test_a_trip_whose_last_day_cannot_exist_gets_422_on_the_start_date_before_generation(
    client: TestClient, generation: list[Any]
) -> None:
    response = client.post(ROUTES, json={**VALID, "start_date": "9999-12-31", "day_count": 2})

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "start_date_too_late",
                "loc": ["body", "start_date"],
                "msg": "Choose an earlier start date: the trip cannot end after 9999-12-31",
            }
        ]
    }
    assert generation == []  # Q-80 (a): nothing is generated or counted


@pytest.mark.usefixtures("logged_in")
def test_two_invalid_interests_get_one_error_for_the_interests_field(client: TestClient) -> None:
    response = client.post(ROUTES, json={**VALID, "interests": ["invalid1", "invalid2"]})

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("literal_error", ["body", "interests", 0])


@pytest.mark.usefixtures("logged_in")
def test_an_accommodation_with_only_a_name_gets_one_error(client: TestClient) -> None:
    response = client.post(ROUTES, json={**VALID, "accommodation": {"name": "Hotel in Taksim"}})

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("missing", ["body", "accommodation", "lat"])


@pytest.mark.usefixtures("logged_in")
def test_every_invalid_field_gets_exactly_one_error(client: TestClient) -> None:
    body = {
        "start_date": "2026-12-18T00:00:00+14:00",
        "day_count": 0,
        "budget_try": "-1.234",
        "budget_level": "luxury",
        "pace": None,
        "visitor_type": "tourist",
        "interests": ["beach", "nightlife", None],
        "accommodation": {"lat": "north", "lon": None, "name": "x" * 201, "city": "Ankara"},
        "role": "admin",
    }

    response = client.post(ROUTES, json=body)

    assert response.status_code == 422
    fields = [error["loc"][1] for error in response.json()["detail"]]
    assert sorted(fields) == sorted(set(body))


@pytest.mark.usefixtures("logged_in")
def test_errors_inside_the_accommodation_name_the_accommodation_field(client: TestClient) -> None:
    body = {**VALID, "accommodation": {"lat": "north", "lon": 28.98, "name": ""}}

    response = client.post(ROUTES, json=body)

    assert response.status_code == 422
    assert {error["loc"][1] for error in response.json()["detail"]} == {"accommodation"}


@pytest.mark.usefixtures("logged_in")
def test_the_accommodation_never_comes_back_in_an_error(client: TestClient) -> None:
    # NFR-15: no submitted value is echoed (`input`, `ctx`), so neither is the accommodation.
    secret = {"lat": 39.9334, "lon": 32.8597, "name": "Grand Hotel Kızılay"}

    response = client.post(ROUTES, json={**VALID, "accommodation": secret})

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    assert error["type"] == "accommodation_outside_istanbul"
    for value in ("39.9334", "32.8597", "Kızılay", json.dumps("Kızılay")[1:-1]):
        assert value not in response.text


@pytest.mark.usefixtures("logged_in")
def test_no_error_echoes_what_was_sent(client: TestClient) -> None:
    body = {**VALID, "budget_try": "12.345", "pace": "sprint", "nickname": "mallory"}

    response = client.post(ROUTES, json=body)

    assert response.status_code == 422
    assert all(set(error) == {"type", "loc", "msg"} for error in response.json()["detail"])
    for value in ("12.345", "sprint", "mallory"):
        assert value not in response.text


@pytest.mark.usefixtures("logged_in")
def test_a_role_in_the_request_is_rejected(client: TestClient) -> None:
    response = client.post(ROUTES, json={**VALID, "role": "admin"})

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "type": "extra_forbidden",
            "loc": ["body", "role"],
            "msg": "Extra inputs are not permitted",
        }
    ]


@pytest.mark.usefixtures("logged_in")
def test_a_body_that_is_not_json_is_rejected(client: TestClient) -> None:
    response = client.post(
        ROUTES, content=b"start_date=2026-12-20", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422


def test_without_a_token_the_answer_is_401(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_db] = lambda: None

    response = client.post(ROUTES, json=VALID)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_without_a_token_an_invalid_request_is_also_401(app: FastAPI, client: TestClient) -> None:
    # The login is checked before the body, so a guest learns nothing about the checks.
    app.dependency_overrides[get_db] = lambda: None

    assert client.post(ROUTES, json={"interests": []}).status_code == 401


def test_the_openapi_document_describes_the_request_and_its_answers(app: FastAPI) -> None:
    operation = app.openapi()["paths"][ROUTES]["post"]

    assert operation["requestBody"]["required"] is True
    assert {"201", "422", "429", "503"} <= set(operation["responses"])
    assert "501" not in operation["responses"]
    schema = app.openapi()["components"]["schemas"]["TripRequest"]
    assert set(schema["required"]) == {
        "start_date",
        "day_count",
        "budget_try",
        "budget_level",
        "pace",
        "interests",
    }
    assert schema["additionalProperties"] is False
