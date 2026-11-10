"""POST /api/v1/auth/login on a real database (WBS-2.2; FR-11, FR-12, NFR-07)."""

import logging
from typing import Any

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential
INCORRECT = {"detail": "E-mail address or password is incorrect"}


def stored(db: Session, email: str) -> Any:
    return db.execute(
        text("SELECT password_hash, last_login_at FROM users WHERE email = :email"),
        {"email": email},
    ).one()


def test_login_returns_a_token_valid_for_60_minutes(api_client: TestClient, make_user: Any) -> None:
    make_user(EMAIL, PASSWORD)

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert (body["token_type"], body["expires_in"]) == ("bearer", 3600)
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 3600
    me = api_client.get(ME, headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_login_ignores_the_case_of_the_email(api_client: TestClient, make_user: Any) -> None:
    make_user(EMAIL, PASSWORD)

    response = api_client.post(LOGIN, json={"email": " Elena@Example.COM", "password": PASSWORD})

    assert response.status_code == 200


def test_login_records_the_login_time(
    api_client: TestClient, db_session: Session, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)
    assert stored(db_session, EMAIL).last_login_at is None

    api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert stored(db_session, EMAIL).last_login_at is not None


def test_unknown_email_and_wrong_password_get_the_same_answer(
    api_client: TestClient, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)

    wrong_password = api_client.post(LOGIN, json={"email": EMAIL, "password": "wrong password 123"})
    unknown_email = api_client.post(
        LOGIN, json={"email": "nobody@example.com", "password": PASSWORD}
    )

    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert response.json() == INCORRECT
        assert response.headers["www-authenticate"] == "Bearer"


def test_inactive_account_gets_the_same_answer_as_a_wrong_password(
    api_client: TestClient, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD, is_active=False)

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert (response.status_code, response.json()) == (401, INCORRECT)


@pytest.mark.parametrize("email", ["no-at-sign", "elena\u0000@example.com", "élena@example.com"])
def test_a_value_that_cannot_be_an_account_gets_the_same_401(
    api_client: TestClient, email: str
) -> None:
    response = api_client.post(LOGIN, json={"email": email, "password": PASSWORD})

    assert (response.status_code, response.json()) == (401, INCORRECT)


def test_login_with_an_unknown_field_is_rejected(api_client: TestClient, make_user: Any) -> None:
    make_user(EMAIL, PASSWORD)

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD, "role": "admin"})

    assert response.status_code == 422


def test_login_rehashes_a_hash_with_old_parameters(
    api_client: TestClient, db_session: Session, make_user: Any
) -> None:
    old_hash = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4).hash(PASSWORD)
    make_user(EMAIL, password_hash=old_hash)

    api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert "$m=19456,t=2,p=1$" in stored(db_session, EMAIL).password_hash


def test_logs_contain_no_email_password_hash_or_token(
    api_client: TestClient, db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        token = api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD}).json()
        api_client.post(LOGIN, json={"email": EMAIL, "password": "wrong password 123"})
        api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})  # duplicate
        api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    password_hash = stored(db_session, EMAIL).password_hash
    for secret in (EMAIL, PASSWORD, "wrong password 123", password_hash, token["access_token"]):
        assert secret not in caplog.text
