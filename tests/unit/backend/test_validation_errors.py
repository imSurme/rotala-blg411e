"""Validation errors name the field but never echo the input (WBS-2.2; NFR-07, FR-10)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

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
    assert error["msg"]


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
