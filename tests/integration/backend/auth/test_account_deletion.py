"""POST /api/v1/account/delete on a real database (WBS-2.2; FR-17, BR-08, NFR-11, NFR-12)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import RouteInterest

pytestmark = pytest.mark.integration

DELETE_ACCOUNT = "/api/v1/account/delete"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential
WRONG = "wrong password 123"
TOO_MANY = {"detail": "Too many wrong passwords. Try again in 15 minutes."}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def delete(client: TestClient, token: str, password: str) -> Any:
    return client.post(DELETE_ACCOUNT, json={"password": password}, headers=bearer(token))


def fail_deletion(client: TestClient, token: str, times: int = 10) -> None:
    for _ in range(times):
        assert delete(client, token, WRONG).status_code == 422


def count(db: Session, sql: str, **params: Any) -> int:
    return int(db.execute(text(sql), params).scalar_one())


def accounts(db: Session, email: str) -> int:
    return count(db, "SELECT count(*) FROM users WHERE email = :email", email=email)


@pytest.fixture
def elena(make_user: Any, make_route: Any, db_session: Session) -> Any:
    """Elena with two saved routes and one draft, one of them with an interest."""
    user = make_user(EMAIL, PASSWORD)
    saved = make_route(user, title="Cultural Istanbul")
    make_route(user, title="Bosphorus evening")
    make_route(user)
    db_session.add(RouteInterest(route_id=saved.id, category_code="museum"))
    db_session.flush()
    return user


def test_deleting_with_the_password_removes_the_account_and_all_its_routes(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    make_user: Any,
    make_route: Any,
    issue_token: Any,
) -> None:
    make_route(make_user("caner@example.com"))  # another traveler's route stays

    response = api_client.post(
        DELETE_ACCOUNT, json={"password": PASSWORD}, headers=bearer(issue_token(elena.id))
    )

    assert response.status_code == 204
    assert response.content == b""
    assert accounts(db_session, EMAIL) == 0
    assert count(db_session, "SELECT count(*) FROM routes WHERE user_id = :id", id=elena.id) == 0
    assert count(db_session, "SELECT count(*) FROM route_interests") == 0
    assert count(db_session, "SELECT count(*) FROM routes") == 1


def test_a_token_issued_before_the_deletion_gets_401(
    api_client: TestClient, elena: Any, issue_token: Any
) -> None:
    token = issue_token(elena.id)
    api_client.post(DELETE_ACCOUNT, json={"password": PASSWORD}, headers=bearer(token))

    response = api_client.get(ME, headers=bearer(token))

    assert response.status_code == 401


def test_a_wrong_password_keeps_the_account_and_is_not_401(
    api_client: TestClient, db_session: Session, elena: Any, issue_token: Any
) -> None:
    token = issue_token(elena.id)

    response = api_client.post(
        DELETE_ACCOUNT, json={"password": "wrong password 123"}, headers=bearer(token)
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "password_incorrect",
                "loc": ["body", "password"],
                "msg": "Password is incorrect",
            }
        ]
    }
    assert accounts(db_session, EMAIL) == 1
    assert api_client.get(ME, headers=bearer(token)).status_code == 200  # still logged in


def test_deleting_without_a_token_gets_401(api_client: TestClient, db_session: Session) -> None:
    response = api_client.post(DELETE_ACCOUNT, json={"password": PASSWORD})

    assert response.status_code == 401


def test_an_unknown_field_is_rejected_and_deletes_nothing(
    api_client: TestClient, db_session: Session, elena: Any, issue_token: Any
) -> None:
    body = {"password": PASSWORD, "confirm": True}

    response = api_client.post(DELETE_ACCOUNT, json=body, headers=bearer(issue_token(elena.id)))

    assert response.status_code == 422
    assert accounts(db_session, EMAIL) == 1


def test_an_administrator_cannot_delete_their_account_through_the_api(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", PASSWORD, role="admin")

    response = api_client.post(
        DELETE_ACCOUNT, json={"password": PASSWORD}, headers=bearer(issue_token(zeynep.id))
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Administrator accounts are removed with the setup command, not through the app"
    }
    assert accounts(db_session, "zeynep@example.com") == 1


# --- Attempt limit (NFR-11, Q-52): the login throttle, keyed by the account's address and IP ---


def test_ten_wrong_passwords_block_deletion_for_15_minutes(
    api_client: TestClient, db_session: Session, elena: Any, issue_token: Any
) -> None:
    token = issue_token(elena.id)
    fail_deletion(api_client, token)

    response = delete(api_client, token, PASSWORD)  # even the right password

    assert (response.status_code, response.json()) == (429, TOO_MANY)
    assert response.headers["retry-after"] == "900"
    assert accounts(db_session, EMAIL) == 1


def test_failed_logins_count_towards_the_deletion_limit(
    api_client: TestClient, db_session: Session, elena: Any, issue_token: Any
) -> None:
    for _ in range(10):
        response = api_client.post(LOGIN, json={"email": EMAIL, "password": WRONG})
        assert response.status_code == 401

    assert delete(api_client, issue_token(elena.id), PASSWORD).status_code == 429
    assert accounts(db_session, EMAIL) == 1


def test_wrong_deletion_passwords_count_towards_the_login_limit(
    api_client: TestClient, elena: Any, issue_token: Any
) -> None:
    fail_deletion(api_client, issue_token(elena.id))

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 429


def test_deletion_from_another_ip_address_is_not_blocked(
    api_client: TestClient,
    client_from: Callable[[str], TestClient],
    db_session: Session,
    elena: Any,
    issue_token: Any,
) -> None:
    token = issue_token(elena.id)
    fail_deletion(api_client, token)

    response = delete(client_from("198.51.100.9"), token, PASSWORD)

    assert response.status_code == 204
    assert accounts(db_session, EMAIL) == 0


def test_a_deletion_clears_the_count_of_the_address(
    api_app: Any, api_client: TestClient, elena: Any, issue_token: Any
) -> None:
    token = issue_token(elena.id)
    fail_deletion(api_client, token, times=3)

    assert delete(api_client, token, PASSWORD).status_code == 204
    assert api_app.state.login_throttle.tracked_keys() == 0


def test_an_administrator_gets_403_and_is_not_counted(
    api_app: Any, api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", PASSWORD, role="admin")

    for _ in range(11):
        response = delete(api_client, issue_token(zeynep.id), WRONG)
        assert response.status_code == 403
    assert api_app.state.login_throttle.tracked_keys() == 0
