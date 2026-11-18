"""The administrator dependency, through a test-only endpoint (WBS-2.2; FR-14, FR-16)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

ADMIN_ONLY = "/api/v1/_test/admin"
ADMIN_REQUIRED = {"detail": "Administrator role required"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_traveler_gets_403(api_client: TestClient, make_user: Any, issue_token: Any) -> None:
    caner = make_user("caner@example.com")

    response = api_client.get(ADMIN_ONLY, headers=bearer(issue_token(caner.id)))

    assert (response.status_code, response.json()) == (403, ADMIN_REQUIRED)


def test_an_administrator_is_allowed(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")

    response = api_client.get(ADMIN_ONLY, headers=bearer(issue_token(zeynep.id)))

    assert (response.status_code, response.json()) == (200, {"id": str(zeynep.id)})


def test_no_token_gets_401_not_403(api_client: TestClient) -> None:
    response = api_client.get(ADMIN_ONLY)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_the_role_comes_from_the_database_not_from_the_token(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")
    token = issue_token(zeynep.id)

    zeynep.role = "traveler"
    db_session.flush()
    assert api_client.get(ADMIN_ONLY, headers=bearer(token)).status_code == 403

    zeynep.role = "admin"
    db_session.flush()
    assert api_client.get(ADMIN_ONLY, headers=bearer(token)).status_code == 200
