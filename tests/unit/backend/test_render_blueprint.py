"""How the staging frontend reaches the API, as `render.yaml` configures it (WBS-10.4, #47).

Through the `/api/*` rewrite of `rotala-web`, Render's proxy sent every user's login to the API,
so login throttling counted all users as one client and blocked them together (Q-50, NFR-11).
The frontend therefore calls the API directly, and the API allows cross-origin browser requests
only from the frontend's origin (NFR-10: "configuration check of the deployment" and "CORS test
with another origin").
"""

from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from fastapi.testclient import TestClient

from app.auth.throttle import MAX_FAILED_LOGINS
from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app

BLUEPRINT = Path(__file__).resolve().parents[3] / "render.yaml"
API_URL = "https://rotala-api.onrender.com"
FRONTEND_ORIGIN = "https://rotala-web.onrender.com"


def service(name: str) -> dict[str, Any]:
    services = yaml.safe_load(BLUEPRINT.read_text(encoding="utf-8"))["services"]
    (found,) = [entry for entry in services if entry["name"] == name]
    return found


def env_value(service_name: str, key: str) -> str:
    (value,) = [
        variable["value"]
        for variable in service(service_name).get("envVars", [])
        if variable["key"] == key
    ]
    return value


def test_the_frontend_build_gets_the_api_address() -> None:
    assert env_value("rotala-web", "VITE_API_BASE_URL") == API_URL


def test_the_blueprint_has_no_api_rewrite() -> None:
    # Only the single-page-app fallback is left. Render keeps a route that is removed from the
    # file, so whether the deployed site still has the old rewrite is checked on Render itself.
    assert service("rotala-web")["routes"] == [
        {"type": "rewrite", "source": "/*", "destination": "/index.html"}
    ]


@pytest.mark.parametrize("name", ["rotala-api", "rotala-web"])
def test_no_service_has_pull_request_previews(name: str) -> None:
    # A frontend preview would call the API from its own origin, which NFR-10 does not allow.
    assert "previews" not in service(name)


def test_only_the_frontend_origin_may_call_the_api() -> None:
    assert env_value("rotala-api", "CORS_ORIGINS") == FRONTEND_ORIGIN


@pytest.fixture
def staging_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The API with the CORS setting from `render.yaml`, read as Render passes it."""
    monkeypatch.setenv("CORS_ORIGINS", env_value("rotala-api", "CORS_ORIGINS"))
    return TestClient(create_app(Settings(_env_file=None)))


def login_preflight(client: TestClient, origin: str) -> httpx2.Response:
    """The preflight a browser sends before the frontend's login request (`postJson`)."""
    return client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )


def test_the_staging_frontend_passes_the_login_preflight(staging_client: TestClient) -> None:
    response = login_preflight(staging_client, FRONTEND_ORIGIN)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


@pytest.mark.parametrize(
    "origin",
    [
        "https://rotala-web-pr-1.onrender.com",  # a pull request preview
        "http://localhost:5173",  # the development server
        "https://evil.example",
    ],
)
def test_other_origins_fail_the_login_preflight(staging_client: TestClient, origin: str) -> None:
    response = login_preflight(staging_client, origin)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_the_frontend_can_read_retry_after_on_a_blocked_login(
    staging_client: TestClient,
) -> None:
    # Cross-origin, a browser shows the page only the safelisted response headers, and
    # `Retry-After` is not one of them (#118 review). The block comes from the throttle, before
    # any database access, so the session is never used.
    staging_client.app.dependency_overrides[get_db] = lambda: None  # type: ignore[attr-defined]
    email = "blocked@example.com"
    for _ in range(MAX_FAILED_LOGINS):
        staging_client.app.state.login_throttle.begin_attempt(email, "testclient")  # type: ignore[attr-defined]

    response = staging_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "not-the-password"},
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert response.status_code == 429
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    exposed = response.headers["access-control-expose-headers"].lower().split(", ")
    assert "retry-after" in exposed
