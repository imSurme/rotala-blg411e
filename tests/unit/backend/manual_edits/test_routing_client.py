"""The routing client of the manual edits comes from the settings (WBS-7.1, #73).

The API tests replace `get_ors_client` with a fake; these tests check the real dependency.
"""

import pytest

from app.api.deps import get_ors_client
from app.core.config import Settings
from app.route_engine.distance import OrsClient

API_KEY = "test-key-not-real-731"


def test_no_routing_client_without_an_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Then every leg is a straight-line estimate with a warning (FR-32)."""
    monkeypatch.delenv("ORS_API_KEY", raising=False)  # litellm may load a developer's .env

    assert get_ors_client(Settings(_env_file=None)) is None


def test_the_routing_client_is_built_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORS_API_KEY", API_KEY)
    monkeypatch.setenv("ORS_BASE_URL", "https://ors.example")

    client = get_ors_client(Settings(_env_file=None))

    assert isinstance(client, OrsClient)
    assert client.base_url == "https://ors.example"
