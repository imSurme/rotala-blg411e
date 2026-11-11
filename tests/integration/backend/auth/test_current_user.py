"""The current-user dependency, through a test-only endpoint (WBS-2.2; FR-14, FR-17, NFR-10)."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth.tokens import create_access_token

pytestmark = pytest.mark.integration

ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
NOT_AUTHENTICATED = {"detail": "Not authenticated"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def assert_not_authenticated(response: Any) -> None:
    assert response.status_code == 401
    assert response.json() == NOT_AUTHENTICATED
    assert response.headers["www-authenticate"] == "Bearer"


def test_no_authorization_header_gets_401(api_client: TestClient) -> None:
    assert_not_authenticated(api_client.get(ME))


def test_other_scheme_gets_401(api_client: TestClient, make_user: Any, issue_token: Any) -> None:
    token = issue_token(make_user(EMAIL).id)

    assert_not_authenticated(api_client.get(ME, headers={"Authorization": f"Basic {token}"}))


def test_valid_token_gives_its_user(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    user = make_user(EMAIL)

    response = api_client.get(ME, headers=bearer(issue_token(user.id)))

    assert response.status_code == 200
    assert response.json() == {"id": str(user.id), "role": "traveler"}


def test_expired_token_gets_401(api_client: TestClient, make_user: Any, issue_token: Any) -> None:
    issued = datetime.now(UTC) - timedelta(minutes=61)

    assert_not_authenticated(
        api_client.get(ME, headers=bearer(issue_token(make_user(EMAIL).id, issued)))
    )


def test_tampered_token_gets_401(api_client: TestClient, make_user: Any, issue_token: Any) -> None:
    header, payload, signature = issue_token(make_user(EMAIL).id).split(".")
    tampered = f"{header}.{payload}.{signature[:-2]}{'AA' if signature[-2:] != 'AA' else 'BB'}"

    assert_not_authenticated(api_client.get(ME, headers=bearer(tampered)))


def test_token_signed_with_another_key_gets_401(api_client: TestClient, make_user: Any) -> None:
    token = create_access_token(make_user(EMAIL).id, secrets.token_urlsafe(48))

    assert_not_authenticated(api_client.get(ME, headers=bearer(token)))


def test_token_of_a_deleted_user_gets_401(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    user = make_user(EMAIL)
    token = issue_token(user.id)
    db_session.delete(user)
    db_session.flush()

    assert_not_authenticated(api_client.get(ME, headers=bearer(token)))


def test_token_of_an_inactive_user_gets_401(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    user = make_user(EMAIL)
    token = issue_token(user.id)
    user.is_active = False
    db_session.flush()

    assert_not_authenticated(api_client.get(ME, headers=bearer(token)))


def test_old_token_does_not_open_a_new_account_with_the_same_email(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    old_user = make_user(EMAIL)
    old_token = issue_token(old_user.id)
    db_session.delete(old_user)
    db_session.flush()
    new_user = make_user(EMAIL)

    assert new_user.id != old_user.id
    assert_not_authenticated(api_client.get(ME, headers=bearer(old_token)))


def test_token_of_an_unknown_user_id_gets_401(api_client: TestClient, issue_token: Any) -> None:
    assert_not_authenticated(api_client.get(ME, headers=bearer(issue_token(uuid.uuid4()))))
