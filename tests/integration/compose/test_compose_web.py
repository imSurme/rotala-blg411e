"""The frontend in Docker Compose, the demo's local fallback (NFR-06, R-01; WBS-10.4, #47).

`docker compose up --build` must start the trip planner next to the API, built as Render builds
it. These tests read the stack as Compose resolves it (`docker compose config`), so they need the
Docker CLI but no running containers. What the running stack serves is checked by curl steps in
CI's Compose smoke test, which a person adds to the workflow (agents do not change workflows).
"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def compose_config(**env: str) -> dict[str, Any]:
    """The stack as `docker compose config` resolves it, with `env` added to the environment."""
    docker = shutil.which("docker")
    if docker is None:
        if os.environ.get("CI"):
            pytest.fail("the Docker CLI is needed for this test in CI")
        pytest.skip("the Docker CLI is not installed")
    result = subprocess.run(  # noqa: S603 (fixed arguments)
        [docker, "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        env={**os.environ, **env},
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def web() -> dict[str, Any]:
    # An empty WEB_PORT makes Compose use the default, whatever the shell or .env sets.
    services = compose_config(WEB_PORT="")["services"]
    assert "web" in services, "docker-compose.yml has no web service"
    return services["web"]


def test_the_web_service_is_built_from_the_frontend(web: dict[str, Any]) -> None:
    assert Path(web["build"]["context"]).resolve() == (REPO_ROOT / "frontend").resolve()
    assert web["build"]["dockerfile"] == "Dockerfile"
    assert (REPO_ROOT / "frontend" / "Dockerfile").is_file()


def test_the_trip_planner_is_on_port_8080_of_this_machine_only(web: dict[str, Any]) -> None:
    # nginx is every browser's address for the API, so the login throttle (NFR-11) would count
    # all devices that reach the stack as one client.
    ports = [(port.get("host_ip"), port["published"], port["target"]) for port in web["ports"]]

    assert ports == [("127.0.0.1", "8080", 8080)]


def test_web_port_changes_the_port() -> None:
    web = compose_config(WEB_PORT="18080")["services"]["web"]

    assert [port["published"] for port in web["ports"]] == ["18080"]


def test_the_web_service_starts_after_the_api_is_healthy(web: dict[str, Any]) -> None:
    assert web["depends_on"]["api"]["condition"] == "service_healthy"


def test_the_web_service_has_a_health_check(web: dict[str, Any]) -> None:
    # `docker compose up --wait`, as CI's smoke test runs it, then waits until it serves the app.
    assert web["healthcheck"]["test"] == [
        "CMD",
        "wget",
        "--quiet",
        "--spider",
        "http://127.0.0.1:8080/",
    ]


def test_a_local_env_file_stays_out_of_the_image() -> None:
    # Vite reads frontend/.env while building, so a staging VITE_API_BASE_URL there would be
    # built into the local image.
    lines = (REPO_ROOT / "frontend" / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]

    assert {".env", ".env.*", "node_modules", "dist"} <= set(rules)
    assert not [rule for rule in rules if rule.startswith("!")]  # no exceptions let one back in
