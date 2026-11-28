"""Validation errors name the field but never echo the input (WBS-2.2; NFR-07, FR-10).

Each field gets at most one error, the first one (WBS-3.1, #41; FR-19).
"""

import asyncio
import json
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from app.api.errors import validation_error_handler
from app.db.session import get_db

REGISTER = "/api/v1/auth/register"


def no_database() -> None:
    """FastAPI opens the session dependency before it reports body errors; no query runs."""
    return None


def test_422_never_echoes_the_password(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_db] = no_database

    response = client.post(REGISTER, json={"email": "elena@example.com", "password": "short7c"})

    assert response.status_code == 422
    assert "short7c" not in response.text


def test_422_keeps_type_field_and_message_only(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_db] = no_database

    response = client.post(REGISTER, json={"email": "elena@example.com", "password": "short7c"})

    (error,) = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    assert error["type"] == "string_too_short"
    assert error["loc"] == ["body", "password"]
    assert error["msg"] == "This password is too short: use at least 8 characters"


def test_422_for_an_unknown_field_does_not_echo_its_value(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_db] = no_database
    body = {"email": "elena@example.com", "password": "correct horse battery", "role": "admin"}

    response = client.post(REGISTER, json=body)

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "type": "extra_forbidden",
            "loc": ["body", "role"],
            "msg": "Extra inputs are not permitted",
        }
    ]


def handle(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The 422 body the app's handler builds from these errors (it does not read the request)."""
    response = asyncio.run(validation_error_handler(None, RequestValidationError(errors)))
    return json.loads(response.body)["detail"]


def test_only_the_first_error_of_each_field_is_kept() -> None:
    # A form shows one message per field (#41, FR-19); the frontend reads `loc[1]` (#43).
    errors = [
        {"type": "literal_error", "loc": ("body", "interests", 0), "msg": "first", "input": "a"},
        {"type": "missing", "loc": ("body", "start_date"), "msg": "Field required"},
        {"type": "literal_error", "loc": ("body", "interests", 1), "msg": "second", "input": "b"},
        {"type": "extra_forbidden", "loc": ("body", "role"), "msg": "Extra inputs", "input": 1},
    ]

    assert handle(errors) == [
        {"type": "literal_error", "loc": ["body", "interests", 0], "msg": "first"},
        {"type": "missing", "loc": ["body", "start_date"], "msg": "Field required"},
        {"type": "extra_forbidden", "loc": ["body", "role"], "msg": "Extra inputs"},
    ]


def test_the_same_field_name_in_another_part_of_the_request_is_another_field() -> None:
    errors = [
        {"type": "int_parsing", "loc": ("query", "page"), "msg": "query"},
        {"type": "int_parsing", "loc": ("body", "page"), "msg": "body"},
        {"type": "missing", "loc": ("body",), "msg": "Field required"},
    ]

    assert [error["msg"] for error in handle(errors)] == ["query", "body", "Field required"]
