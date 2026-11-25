"""Acceptance tests: the @SC-04 scenarios of tests/acceptance/features/accounts.feature.

Covered here: FR-11, FR-12, FR-17 (WBS-2.2, #22), and FR-14 and FR-15 with the saved-route
endpoints of WBS-9.1 (#71), which are "My routes". The routes are inserted directly, as
generation will store them, because routes are generated only from WBS-4.4.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import tokens

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
DELETE_ACCOUNT = "/api/v1/account/delete"
MY_ROUTES = "/api/v1/routes"


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("elena@example.com", "wrong password 123"),
        ("nobody@example.com", "correct horse battery"),
    ],
)
def test_SC04_a_failed_login_does_not_reveal_which_value_was_wrong(
    api_client: TestClient, make_user: Any, email: str, password: str
) -> None:
    # Given an account exists for "elena@example.com" with password "correct horse battery"
    make_user("elena@example.com", "correct horse battery")

    # When someone logs in with e-mail "<email>" and password "<password>"
    response = api_client.post(LOGIN, json={"email": email, "password": password})

    # Then the login is rejected with the message "E-mail address or password is incorrect"
    assert response.status_code == 401
    assert response.json() == {"detail": "E-mail address or password is incorrect"}


def test_SC04_an_access_token_expires_after_60_minutes(
    api_client: TestClient, make_user: Any, make_route: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    credentials = {"email": "elena@example.com", "password": "correct horse battery"}
    elena = make_user(**credentials)

    # Given Elena logged in at 10:00 (61 minutes before now, so "now" is 11:01)
    ten_o_clock = datetime.now(UTC) - timedelta(minutes=61)
    with monkeypatch.context() as clock:
        clock.setattr(tokens, "utcnow", lambda: ten_o_clock)
        old_token = api_client.post(LOGIN, json=credentials).json()["access_token"]
    # And she has a draft route
    draft = make_route(elena)

    # When she opens "My routes" at 11:01
    response = api_client.get(MY_ROUTES, headers={"Authorization": f"Bearer {old_token}"})

    # Then she is asked to log in again
    assert response.status_code == 401
    # And after logging in she finds her draft route under "My routes"
    new_token = api_client.post(LOGIN, json=credentials).json()["access_token"]
    response = api_client.get(MY_ROUTES, headers={"Authorization": f"Bearer {new_token}"})
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["drafts"]] == [str(draft.id)]


def test_SC04_route_operations_need_a_login(api_client: TestClient) -> None:
    # When a request to list saved routes is sent without an access token
    response = api_client.get(MY_ROUTES)

    # Then the request is rejected as unauthenticated (HTTP 401)
    assert response.status_code == 401


def test_SC04_a_traveler_cannot_open_another_travelers_route(
    api_client: TestClient, make_user: Any, make_route: Any, issue_token: Any
) -> None:
    # Given Elena owns the saved route "Cultural Istanbul"
    route = make_route(make_user("elena@example.com"), title="Cultural Istanbul")
    # And Caner is logged in
    caner = make_user("caner@example.com")

    # When Caner requests that route by its identifier
    response = api_client.get(
        f"{MY_ROUTES}/{route.id}", headers={"Authorization": f"Bearer {issue_token(caner.id)}"}
    )

    # Then the answer is "route not found" (HTTP 404)
    assert (response.status_code, response.json()) == (404, {"detail": "Route not found"})


def test_SC04_deleting_the_account_deletes_the_travelers_routes_and_access(
    api_client: TestClient,
    db_session: Session,
    make_user: Any,
    make_route: Any,
    issue_token: Any,
) -> None:
    # Given Elena is logged in with an access token issued at 10:00 (5 minutes before now)
    elena = make_user("elena@example.com", "correct horse battery")
    token_of_ten_o_clock = issue_token(elena.id, datetime.now(UTC) - timedelta(minutes=5))
    # And she has two saved routes and one draft
    make_route(elena, title="Cultural Istanbul")
    make_route(elena, title="Bosphorus evening")
    make_route(elena)

    # When she deletes her account at 10:05 and confirms it with her password
    response = api_client.post(
        DELETE_ACCOUNT,
        json={"password": "correct horse battery"},
        headers={"Authorization": f"Bearer {token_of_ten_o_clock}"},
    )
    assert response.status_code == 204

    # Then her account no longer exists
    users = db_session.execute(
        text("SELECT count(*) FROM users WHERE email = 'elena@example.com'")
    ).scalar_one()
    assert users == 0
    # And none of her routes exists
    routes = db_session.execute(
        text("SELECT count(*) FROM routes WHERE user_id = :id"), {"id": elena.id}
    ).scalar_one()
    assert routes == 0
    # And a request with the token issued at 10:00 is rejected as unauthenticated (HTTP 401)
    response = api_client.get(
        MY_ROUTES, headers={"Authorization": f"Bearer {token_of_ten_o_clock}"}
    )
    assert response.status_code == 401
