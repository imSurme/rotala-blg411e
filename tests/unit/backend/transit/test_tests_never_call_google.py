"""No test ever reaches Google Routes (FR-69, R17 #177; #219 review, Celil 1).

`tests/conftest.py` removes a `GOOGLE_ROUTES_API_KEY` exported in the shell (as #210 does for the
LLM variables) and fails any test that looks up a Google API host, even from a worker thread whose
error the service only logs. The end-to-end API (`tests/e2e/api_with_scripted_llm.py`) turns the
provider off too.
"""

import importlib.util
import os
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import Settings
from app.route_engine.distance import Coordinate
from app.transit.client import GoogleRoutesClient

E2E_API = Path(__file__).resolve().parents[3] / "e2e" / "api_with_scripted_llm.py"


def test_a_key_exported_in_the_shell_is_removed_before_the_tests() -> None:
    assert "GOOGLE_ROUTES_API_KEY" not in {name.upper() for name in os.environ}
    assert Settings(_env_file=None).google_routes_api_key is None


def test_looking_up_a_google_api_host_fails_the_test(google_api_lookups: list[str]) -> None:
    with pytest.raises(RuntimeError, match="tests never call"):
        socket.getaddrinfo("routes.googleapis.com", 443)

    assert google_api_lookups == ["routes.googleapis.com"]
    google_api_lookups.clear()  # expected here; any other test with one fails


def test_the_real_client_with_a_made_up_key_never_reaches_google(
    google_api_lookups: list[str],
) -> None:
    client = GoogleRoutesClient("not-a-real-key")
    with pytest.raises(RuntimeError, match="tests never call"):
        client.transit(
            Coordinate(lat=41.0, lon=28.9),
            Coordinate(lat=41.1, lon=29.0),
            datetime(2026, 12, 26, 7, 0, tzinfo=UTC),
            timeout=1.0,
        )

    assert google_api_lookups == ["routes.googleapis.com"]
    google_api_lookups.clear()


def test_the_end_to_end_api_turns_the_transit_provider_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_ROUTES_API_KEY", "not-a-real-key")
    spec = importlib.util.spec_from_file_location("api_with_scripted_llm", E2E_API)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    settings = module.e2e_settings()

    assert settings.google_routes_api_key is None
    assert settings.ors_api_key is None
