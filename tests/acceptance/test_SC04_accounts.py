"""Acceptance tests: the @SC-04 scenarios of tests/acceptance/features/accounts.feature.

Covered here (WBS-2.2, PR A): FR-12 and the token part of FR-11. Completed later:
- "An access token expires after 60 minutes": "she finds her draft route under My routes"
  needs the saved-routes endpoints (WBS-9.1); a test-only protected endpoint stands in for
  "My routes" until then.
- "Route operations need a login" (FR-14) and "A traveler cannot open another traveler's route"
  (FR-15) need the route endpoints of WBS-9.1.
- "Deleting the account deletes the traveler's routes and access" (FR-17): PR B of #22.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.auth import tokens

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
MY_ROUTES_STAND_IN = "/api/v1/_test/me"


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
    api_client: TestClient, make_user: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    credentials = {"email": "elena@example.com", "password": "correct horse battery"}
    make_user(**credentials)

    # Given Elena logged in at 10:00 (61 minutes before now, so "now" is 11:01)
    ten_o_clock = datetime.now(UTC) - timedelta(minutes=61)
    with monkeypatch.context() as clock:
        clock.setattr(tokens, "utcnow", lambda: ten_o_clock)
        old_token = api_client.post(LOGIN, json=credentials).json()["access_token"]

    # When she opens "My routes" at 11:01
    response = api_client.get(MY_ROUTES_STAND_IN, headers={"Authorization": f"Bearer {old_token}"})

    # Then she is asked to log in again
    assert response.status_code == 401
    # And after logging in she can open it again (her draft route: WBS-9.1)
    new_token = api_client.post(LOGIN, json=credentials).json()["access_token"]
    response = api_client.get(MY_ROUTES_STAND_IN, headers={"Authorization": f"Bearer {new_token}"})
    assert response.status_code == 200
