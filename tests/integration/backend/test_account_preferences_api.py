"""The traveler's usual trip choices, which a new trip form starts with (CR-19, NFR-12)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

PREFERENCES = "/api/v1/account/preferences"
NONE = {"pace": None, "budget_level": None, "transport_mode": None, "interests": []}
MINE = {
    "pace": "relaxed",
    "budget_level": "mid_range",
    "transport_mode": "transit",
    "interests": ["museum", "park"],
}


@pytest.fixture
def headers_of(
    make_user: Callable[..., Any], issue_token: Callable[..., str]
) -> Callable[[str], dict[str, str]]:
    def make(email: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {issue_token(make_user(email).id)}"}

    return make


def test_preferences_are_empty_until_saved_and_belong_to_one_traveler(
    api_client: TestClient, headers_of: Callable[[str], dict[str, str]]
) -> None:
    elena, caner = headers_of("elena@example.com"), headers_of("caner@example.com")
    assert api_client.get(PREFERENCES, headers=elena).json() == NONE

    saved = api_client.put(PREFERENCES, headers=elena, json=MINE)

    assert (saved.status_code, saved.json()) == (200, MINE)
    assert api_client.get(PREFERENCES, headers=elena).json() == MINE
    assert api_client.get(PREFERENCES, headers=caner).json() == NONE
    assert api_client.get("/api/v1/account/export", headers=elena).json()["preferences"] == MINE


def test_saving_replaces_everything_and_empties_what_is_left_out(
    api_client: TestClient, headers_of: Callable[[str], dict[str, str]]
) -> None:
    elena = headers_of("elena@example.com")
    api_client.put(PREFERENCES, headers=elena, json=MINE)

    api_client.put(
        PREFERENCES, headers=elena, json={"pace": "normal", "interests": ["park", "park"]}
    )

    assert api_client.get(PREFERENCES, headers=elena).json() == {
        **NONE,
        "pace": "normal",
        "interests": ["park"],
    }


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"pace": "fast"}, "pace"),
        ({"interests": ["casino"]}, "interests"),
        ({"accommodation": "Hotel"}, "accommodation"),
    ],
)
def test_unknown_values_and_fields_are_refused(
    api_client: TestClient,
    headers_of: Callable[[str], dict[str, str]],
    body: dict[str, Any],
    field: str,
) -> None:
    elena = headers_of("elena@example.com")

    response = api_client.put(PREFERENCES, headers=elena, json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][:2] == ["body", field]
    assert api_client.get(PREFERENCES, headers=elena).json() == NONE
