"""AC4: application wiring: OpenAPI metadata, CORS policy, unknown routes."""

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app as app_package

FRONTEND_ORIGIN = "http://localhost:5173"


def preflight(client: TestClient, path: str, origin: str) -> httpx2.Response:
    """Send the CORS preflight request a browser makes before a cross-origin GET."""
    return client.options(path, headers={"Origin": origin, "Access-Control-Request-Method": "GET"})


def test_openapi_metadata(client: TestClient) -> None:
    info = client.get("/openapi.json").json()["info"]

    assert info["title"] == "Rotala API"
    assert info["version"] == app_package.__version__


def test_cors_allows_the_configured_frontend(client: TestClient) -> None:
    response = preflight(client, "/health", FRONTEND_ORIGIN)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


def test_cors_rejects_other_origins(client: TestClient) -> None:
    response = preflight(client, "/health", "https://evil.example")

    assert "access-control-allow-origin" not in response.headers


def test_unknown_route_returns_404(client: TestClient) -> None:
    assert client.get("/does-not-exist").status_code == 404


def test_module_level_app_for_uvicorn() -> None:
    from app.main import app

    assert isinstance(app, FastAPI)
