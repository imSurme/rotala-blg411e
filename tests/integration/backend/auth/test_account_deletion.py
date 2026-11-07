"""POST /api/v1/account/delete on a real database (WBS-2.2; FR-17, BR-08, NFR-12)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import RouteInterest

pytestmark = pytest.mark.integration

DELETE_ACCOUNT = "/api/v1/account/delete"
ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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
