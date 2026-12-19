"""No test ever reaches Google Routes (FR-69, R17 #177; #219 reviews, Celil 1 and 3).

`tests/conftest.py` sets `GOOGLE_ROUTES_API_KEY` to empty, which beats a key in `.env`, so the app's
effective setting is off; it replaces the client's transport with a guard, so a client built with
a made-up key opens no connection, not even to a proxy from the environment; and it fails any test
that looks up a Google API host, even from a worker thread whose error the service only logs. The
end-to-end API (`tests/e2e/api_with_scripted_llm.py`) turns the provider off too.
"""

import contextlib
import importlib.util
import os
import socket
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import Settings
from app.route_engine.distance import Coordinate
from app.transit import client as transit_client
from app.transit.client import ROUTES_URL, GoogleRoutesClient, https_post

E2E_API = Path(__file__).resolve().parents[3] / "e2e" / "api_with_scripted_llm.py"


def test_the_key_is_empty_in_the_tests_even_with_one_in_dotenv(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("GOOGLE_ROUTES_API_KEY=a-key-in-a-developers-dotenv\n", encoding="utf-8")

    assert os.environ["GOOGLE_ROUTES_API_KEY"] == ""
    assert Settings(_env_file=dotenv).google_routes_api_key is None
    assert Settings(_env_file=None).google_routes_api_key is None


def test_looking_up_a_google_api_host_fails_the_test(google_api_lookups: list[str]) -> None:
    with pytest.raises(RuntimeError, match="tests never call"):
        socket.getaddrinfo("routes.googleapis.com", 443)

    assert google_api_lookups == ["routes.googleapis.com"]
    google_api_lookups.clear()  # expected here; any other test with one fails


def test_the_real_client_with_a_made_up_key_never_opens_a_connection(
    google_api_lookups: list[str],
) -> None:
    assert transit_client.TRANSPORT is not https_post
    client = GoogleRoutesClient("not-a-real-key")
    with pytest.raises(RuntimeError, match="tests never call"):
        client.transit(
            Coordinate(lat=41.0, lon=28.9),
            Coordinate(lat=41.1, lon=29.0),
            datetime(2026, 12, 26, 7, 0, tzinfo=UTC),
            timeout=1.0,
        )

    assert google_api_lookups == [ROUTES_URL]
    google_api_lookups.clear()


def test_a_proxy_from_the_environment_is_never_used(
    monkeypatch: pytest.MonkeyPatch, google_api_lookups: list[str]
) -> None:
    # Celil's probe: with HTTPS_PROXY on a local port, urllib connected to it without a lookup.
    proxy = socket.socket()
    proxy.bind(("127.0.0.1", 0))
    proxy.listen()
    proxy.settimeout(0.5)
    connected: list[object] = []

    def accept() -> None:
        with contextlib.suppress(OSError):
            connected.append(proxy.accept())

    waiter = threading.Thread(target=accept)
    waiter.start()
    address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, address)
    try:
        with pytest.raises(RuntimeError, match="tests never call"):
            https_post(ROUTES_URL, {"X-Goog-Api-Key": "not-a-real-key"}, b"{}", 1.0)
    finally:
        waiter.join(2)
        proxy.close()

    assert connected == []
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
