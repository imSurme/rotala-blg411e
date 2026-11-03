"""AC1 and AC2: liveness and readiness endpoints."""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db.session import get_db


class FakeSession:
    """Stands in for a SQLAlchemy session; optionally fails like an unreachable database."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.statements: list[str] = []

    def execute(self, statement: object) -> None:
        self.statements.append(str(statement))
        if self.error is not None:
            raise self.error


def use_session(app: FastAPI, session: FakeSession) -> None:
    app.dependency_overrides[get_db] = lambda: session


def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_liveness_does_not_touch_the_database(app: FastAPI, client: TestClient) -> None:
    def no_database() -> None:
        raise AssertionError("liveness must not open a database session")

    app.dependency_overrides[get_db] = no_database

    assert client.get("/health").status_code == 200


def test_readiness_ok_when_database_answers(app: FastAPI, client: TestClient) -> None:
    session = FakeSession()
    use_session(app, session)

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert session.statements == ["SELECT 1"]


def test_readiness_503_without_leaking_error_details(app: FastAPI, client: TestClient) -> None:
    connection_error = 'password authentication failed for user "rotala"'
    use_session(app, FakeSession(OperationalError("SELECT 1", {}, Exception(connection_error))))

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
    assert "password" not in response.text


def test_readiness_failure_is_logged(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    use_session(app, FakeSession(OperationalError("SELECT 1", {}, Exception("timeout"))))

    with caplog.at_level(logging.WARNING, logger="app.api.routes.health"):
        client.get("/health/ready")

    assert "database unreachable" in caplog.text
