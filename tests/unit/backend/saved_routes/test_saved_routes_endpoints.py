"""The saved-route endpoints without a database (WBS-9.1, #71).

The OpenAPI document names every error the page handles (401, 404, 409, 422), the login is
checked before the body and the query are (FR-14), and the warning for a deactivated place
(FR-60, FR-65) is computed from the stops alone.
"""

import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import routes
from app.db.session import get_db
from app.route_engine.warning_codes import PLACE_INACTIVE
from app.saved_routes.service import delete_expired_drafts, inactive_place_warnings
from app.schemas.route import RouteDay, RouteStop, RouteWarning
from app.schemas.stored_route import StoredPlace

ROUTES = "/api/v1/routes"
ONE_ROUTE = f"{ROUTES}/{{route_id}}"
VISIT_DETAILS = f"{ONE_ROUTE}/places/{{place_id}}"
ANY_ID = "00000000-0000-0000-0000-000000000000"


@pytest.mark.parametrize(
    ("method", "path", "errors"),
    [
        ("get", ROUTES, {"401"}),
        ("get", ONE_ROUTE, {"401", "404", "422"}),
        ("patch", ONE_ROUTE, {"401", "404", "409", "422"}),
        ("delete", ONE_ROUTE, {"401", "404", "409", "422"}),
        ("get", VISIT_DETAILS, {"401", "404", "422"}),
    ],
)
def test_the_openapi_document_names_the_errors_of_each_operation(
    app: FastAPI, method: str, path: str, errors: set[str]
) -> None:
    operation = app.openapi()["paths"][path][method]

    assert errors <= set(operation["responses"])
    assert operation["security"] == [{"HTTPBearer": []}]


def schema_of(app: FastAPI, path: str, method: str = "get") -> dict[str, Any]:
    """The schema of an operation's 200 answer."""
    content = app.openapi()["paths"][path][method]["responses"]["200"]["content"]
    name = content["application/json"]["schema"]["$ref"].split("/")[-1]
    return app.openapi()["components"]["schemas"][name]


def test_a_route_answer_documents_its_transport_and_day_totals(app: FastAPI) -> None:
    schema = schema_of(app, ONE_ROUTE)

    assert {"transport_try", "day_totals"} <= set(schema["required"])
    assert "FR-54" in schema["properties"]["day_totals"]["description"]


def test_the_visit_details_document_hours_costs_and_fee(app: FastAPI) -> None:
    schema = schema_of(app, VISIT_DETAILS)

    assert {"address", "website", "hours", "planned_cost_try", "current_fee"} <= set(
        schema["required"]
    )


@pytest.mark.parametrize(
    ("endpoint", "service", "arguments"),
    [
        (routes.open_route, "stored_route", {}),
        (
            routes.visit_of_place,
            "visit_details",
            {"place_id": 1, "settings": SimpleNamespace(eur_try_rate=Decimal("38.00"))},
        ),
    ],
)
def test_reading_a_route_locks_it_while_the_answer_is_built(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: Callable[..., Any],
    service: str,
    arguments: dict[str, Any],
) -> None:
    """FOR SHARE, so a change or a deletion cannot come in between (DatabaseSchema.md §3.3)."""
    locks: list[dict[str, bool]] = []
    monkeypatch.setattr(
        routes, "get_owned_route_or_404", lambda db, route_id, user, **lock: locks.append(lock)
    )
    monkeypatch.setattr(routes, service, lambda *args: "answer")

    assert endpoint(route_id=uuid.uuid4(), user=None, db=None, **arguments) == "answer"
    assert locks == [{"lock_for_reading": True}]


def test_a_title_change_needs_the_version_and_the_title_and_nothing_else(app: FastAPI) -> None:
    operation = app.openapi()["paths"][ONE_ROUTE]["patch"]
    name = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
    schema = app.openapi()["components"]["schemas"][name]

    assert set(schema["required"]) == {"version", "title"}
    assert schema["additionalProperties"] is False


def test_deletion_needs_the_version_in_the_query(app: FastAPI) -> None:
    parameters = app.openapi()["paths"][ONE_ROUTE]["delete"]["parameters"]
    version = next(parameter for parameter in parameters if parameter["name"] == "version")

    assert (version["in"], version["required"]) == ("query", True)


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [("patch", f"{ROUTES}/{ANY_ID}", {"title": ""}), ("delete", f"{ROUTES}/{ANY_ID}", None)],
)
def test_without_a_token_an_invalid_change_is_also_401(
    app: FastAPI, client: TestClient, method: str, url: str, body: Any
) -> None:
    # The login is checked before the body and the query, so a guest learns nothing about them.
    app.dependency_overrides[get_db] = lambda: None

    assert client.request(method, url, json=body).status_code == 401


def visit(position: int, place_id: int) -> RouteStop:
    start = 540 + 60 * (position - 1)
    return RouteStop(
        position=position,
        kind="visit",
        place_id=place_id,
        arrival_minute=start,
        departure_minute=start + 45,
    )


def meal(position: int) -> RouteStop:
    start = 540 + 60 * (position - 1)
    return RouteStop(position=position, kind="meal", arrival_minute=start, departure_minute=start)


def place(*, active: bool) -> StoredPlace:
    return StoredPlace(
        name="Müze", name_en=None, category_code="museum", lat=41.0, lon=29.0, is_active=active
    )


def test_each_visit_of_an_inactive_place_gets_one_warning_in_route_order() -> None:
    days = [
        RouteDay(day_number=1, stops=[visit(1, 10), meal(2), visit(3, 11)]),
        RouteDay(day_number=2, stops=[visit(1, 12)]),
    ]
    places = {10: place(active=True), 11: place(active=False), 12: place(active=False)}

    assert inactive_place_warnings(days, places) == [
        RouteWarning(code=PLACE_INACTIVE, day=1, position=3),
        RouteWarning(code=PLACE_INACTIVE, day=2, position=1),
    ]


def test_a_route_of_active_places_and_meals_gets_no_warning() -> None:
    days = [RouteDay(day_number=1, stops=[meal(1), visit(2, 10)])]

    assert inactive_place_warnings(days, {10: place(active=True)}) == []


def test_the_cleanup_needs_a_moment_with_a_time_zone() -> None:
    # A naive time would be read in the database session's time zone, which may not be UTC.
    with pytest.raises(ValueError, match="timezone-aware"):
        delete_expired_drafts(None, datetime(2026, 12, 18, 9, 0))  # type: ignore[arg-type]
