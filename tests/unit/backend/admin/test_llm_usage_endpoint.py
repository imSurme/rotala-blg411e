"""GET /api/v1/admin/llm-usage: the range checks and the role (WBS-2.2, #23 PR D; FR-16, FR-66).

The login is replaced by a fixed user and the query by a stub here; the real token check and the
query on `llm_calls` are in tests/integration/backend/test_llm_usage_api.py.
"""

import uuid
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.llm_usage import build_report
from app.api.deps import get_current_user
from app.api.routes import admin
from app.db.session import get_db

USAGE = "/api/v1/admin/llm-usage"


def log_in(app: FastAPI, role: str) -> None:
    user = SimpleNamespace(id=uuid.uuid4(), role=role, is_active=True)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: None


@pytest.fixture
def queried(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> list[tuple[date, date]]:
    """Log in as an administrator; the stub records each range that reaches the query."""
    log_in(app, "admin")
    calls: list[tuple[date, date]] = []

    def fake_usage(db: Any, start: date, end: date) -> Any:
        calls.append((start, end))
        return build_report(start, end, [])

    monkeypatch.setattr(admin, "llm_usage", fake_usage)
    return calls


def test_a_range_of_31_days_is_allowed(client: TestClient, queried: list[Any]) -> None:
    response = client.get(USAGE, params={"from": "2026-12-01", "to": "2026-12-31"})

    assert response.status_code == 200
    assert len(response.json()["days"]) == 31
    assert queried == [(date(2026, 12, 1), date(2026, 12, 31))]


def test_one_day_is_allowed(client: TestClient, queried: list[Any]) -> None:
    response = client.get(USAGE, params={"from": "2026-12-01", "to": "2026-12-01"})

    assert response.status_code == 200
    assert [day["date"] for day in response.json()["days"]] == ["2026-12-01"]


def test_32_days_get_422(client: TestClient, queried: list[Any]) -> None:
    response = client.get(USAGE, params={"from": "2026-12-01", "to": "2027-01-01"})

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "date_range_too_long",
                "loc": ["query", "to"],
                "msg": "The range can be at most 31 days",
            }
        ]
    }
    assert queried == []


def test_from_after_to_gets_422(client: TestClient, queried: list[Any]) -> None:
    response = client.get(USAGE, params={"from": "2026-12-02", "to": "2026-12-01"})

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "date_range_reversed",
                "loc": ["query", "to"],
                "msg": "`to` must not be before `from`",
            }
        ]
    }
    assert queried == []


@pytest.mark.parametrize(
    ("params", "missing"),
    [
        ({"to": "2026-12-07"}, ["from"]),
        ({"from": "2026-12-01"}, ["to"]),
        ({}, ["from", "to"]),
    ],
)
def test_a_missing_date_gets_422(
    client: TestClient, queried: list[Any], params: dict[str, str], missing: list[str]
) -> None:
    response = client.get(USAGE, params=params)

    assert response.status_code == 422
    assert [(e["type"], e["loc"]) for e in response.json()["detail"]] == [
        ("missing", ["query", name]) for name in missing
    ]
    assert queried == []


@pytest.mark.parametrize("value", ["2026-13-01", "01.12.2026", "yesterday"])
def test_a_malformed_date_gets_422_without_echoing_it(
    client: TestClient, queried: list[Any], value: str
) -> None:
    response = client.get(USAGE, params={"from": value, "to": "2026-12-07"})

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["loc"] == ["query", "from"]
    assert value not in response.text
    assert queried == []


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-01T00:00:00",  # a midnight datetime, which pydantic alone reads as a date
        "2026-12-01T00:00:00+14:00",  # ... ignoring its time zone
        "1764547200",  # a Unix time (2026-12-01 00:00 UTC), which pydantic alone also accepts
        "1764547200.0",
        "２０２６-12-01",  # full-width digits match \d  # noqa: RUF001
        "2026-12-1",
        "2026-02-30",
    ],
)
@pytest.mark.parametrize("name", ["from", "to"])
def test_only_yyyy_mm_dd_is_a_date(
    client: TestClient, queried: list[Any], name: str, value: str
) -> None:
    # The contract of #23 and the OpenAPI description say YYYY-MM-DD (review of PR D).
    params = {"from": "2026-12-01", "to": "2026-12-01", name: value}

    response = client.get(USAGE, params=params)

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "type": "date_parsing",
            "loc": ["query", name],
            "msg": "Input should be a valid date in the format YYYY-MM-DD",
        }
    ]
    assert queried == []


def test_the_documented_parameters_are_dates_in_yyyy_mm_dd(app: FastAPI) -> None:
    parameters = app.openapi()["paths"][USAGE]["get"]["parameters"]

    for parameter in parameters:
        assert parameter["schema"]["format"] == "date"
        assert "YYYY-MM-DD" in parameter["description"]


def test_a_traveler_gets_403_and_nothing_is_queried(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_in(app, "traveler")
    monkeypatch.setattr(admin, "llm_usage", lambda *args: pytest.fail("queried for a traveler"))

    response = client.get(USAGE, params={"from": "2026-12-01", "to": "2026-12-07"})

    assert (response.status_code, response.json()) == (
        403,
        {"detail": "Administrator role required"},
    )


def test_the_endpoint_is_documented_with_its_query_names(app: FastAPI) -> None:
    operation = app.openapi()["paths"][USAGE]["get"]

    assert [(p["name"], p["in"], p["required"]) for p in operation["parameters"]] == [
        ("from", "query", True),
        ("to", "query", True),
    ]
