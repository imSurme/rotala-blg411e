"""Acceptance tests: the @SC-01 scenarios of tests/acceptance/features/accounts.feature."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.passwords import is_common_password

pytestmark = pytest.mark.integration

REGISTER = "/api/v1/auth/register"
ME = "/api/v1/_test/me"
VALID_PASSWORD = "correct horse battery"  # noqa: S105 - test credential


def account(db: Session, email: str) -> Any:
    return db.execute(
        text("SELECT email, role FROM users WHERE lower(email) = lower(:email)"),
        {"email": email},
    ).one_or_none()


def test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler(
    api_client: TestClient, db_session: Session
) -> None:
    # Given no account exists for "elena@example.com"
    assert account(db_session, "elena@example.com") is None

    # When a guest registers with e-mail "Elena@Example.com" and password "correct horse battery"
    response = api_client.post(
        REGISTER, json={"email": "Elena@Example.com", "password": "correct horse battery"}
    )

    # Then an account for "elena@example.com" with role "traveler" exists
    assert response.status_code == 201
    assert tuple(account(db_session, "elena@example.com")) == ("elena@example.com", "traveler")
    # And the new user is logged in
    token = response.json()["access_token"]
    assert api_client.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 200


@pytest.mark.parametrize(("field", "value"), [("role", "admin"), ("nickname", "mal")])
def test_SC01_a_registration_with_an_extra_field_is_rejected(
    api_client: TestClient, db_session: Session, field: str, value: str
) -> None:
    # When a guest registers with e-mail "mallory@example.com", a valid password and the extra
    # field "<field>" set to "<value>"
    body = {"email": "mallory@example.com", "password": VALID_PASSWORD, field: value}
    response = api_client.post(REGISTER, json=body)

    # Then the registration is rejected as invalid
    assert response.status_code == 422
    # And no account exists for "mallory@example.com"
    assert account(db_session, "mallory@example.com") is None


def test_SC01_an_email_address_can_have_only_one_account(
    api_client: TestClient, make_user: Any
) -> None:
    # Given an account exists for "elena@example.com"
    make_user("elena@example.com")

    # When a guest registers with e-mail "ELENA@example.com" and a valid password
    response = api_client.post(
        REGISTER, json={"email": "ELENA@example.com", "password": VALID_PASSWORD}
    )

    # Then the registration is rejected
    assert response.status_code == 422
    # And the e-mail field says "An account with this e-mail address already exists"
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "email"]
    assert error["msg"] == "An account with this e-mail address already exists"


def test_SC01_a_common_password_is_rejected(api_client: TestClient, db_session: Session) -> None:
    # Given "password123" is in the list of common passwords
    assert is_common_password("password123")

    # When a guest registers with e-mail "new@example.com" and password "password123"
    response = api_client.post(
        REGISTER, json={"email": "new@example.com", "password": "password123"}
    )

    # Then the registration is rejected
    assert response.status_code == 422
    assert account(db_session, "new@example.com") is None
    # And the password field says that the password is too common
    (error,) = response.json()["detail"]
    assert (error["loc"], error["type"]) == (["body", "password"], "password_too_common")
