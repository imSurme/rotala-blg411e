"""NFR-32: one log line per request, and startup warnings for missing provider keys (#152)."""

import logging
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.log_setup import REQUEST_LOGGER, missing_key_warnings, route_template
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
LINE = re.compile(
    r"^(?P<method>[A-Z]+) (?P<path>\S+|\(no route\)) (?P<status>\d{3}) (?P<ms>\d+) ms$"
)
ROUTE_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"


def request_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == REQUEST_LOGGER]


def test_logs_method_route_template_status_and_duration(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    client.get(f"/api/v1/routes/{ROUTE_ID}")

    (line,) = request_lines(caplog)
    match = LINE.match(line)
    assert match, line
    assert match["method"] == "GET"
    # The template, not the route's ID (no identifiers in the log, CONTRIBUTING §9).
    assert match["path"] == "/api/v1/routes/{route_id}"
    assert match["status"] == "401"


def test_query_string_is_never_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    client.get("/api/v1/places/search", params={"q": "someone@example.com"})

    (line,) = request_lines(caplog)
    assert line.startswith("GET /api/v1/places/search ")
    assert "example" not in line
    assert "?" not in line


def test_unknown_path_is_not_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    client.get("/someone@example.com?token=abc")

    (line,) = request_lines(caplog)
    assert LINE.match(line)
    assert line.startswith("GET (no route) 404 ")


def test_a_redirect_does_not_log_the_id_in_its_path(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    client.get(f"/api/v1/routes/{ROUTE_ID}/", follow_redirects=False)

    lines = request_lines(caplog)
    assert lines
    assert all(ROUTE_ID not in line for line in lines)


def test_a_failing_handler_is_logged_as_500(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    app = create_app(settings)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("boom")

    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/boom").status_code == 500

    (line,) = request_lines(caplog)
    assert line.startswith("GET /boom 500 ")


def test_every_request_is_logged_once(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    client.get("/health")
    client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )

    lines = request_lines(caplog)
    assert len(lines) == 2
    assert lines[0].startswith("GET /health 200 ")
    assert lines[1].startswith("OPTIONS (no route) 200 ")  # answered by CORS before routing


def test_request_lines_reach_the_console_at_info(app: FastAPI) -> None:
    """Under Uvicorn the root logger has no handler, so the app's loggers need their own."""
    logger = logging.getLogger("app")

    assert logger.getEffectiveLevel() <= logging.INFO
    assert logger.handlers


def test_warns_for_each_missing_provider_key() -> None:
    settings = Settings(_env_file=None, gemini_api_key=None, groq_api_key=None, ors_api_key=None)

    warnings = missing_key_warnings(settings)

    assert len(warnings) == 3
    assert any("GEMINI_API_KEY" in w for w in warnings)
    assert any("GROQ_API_KEY" in w for w in warnings)
    assert any("ORS_API_KEY" in w for w in warnings)


def test_blank_keys_from_env_example_count_as_missing() -> None:
    """A `.env` copied from `.env.example` without filling it in has blank keys. Generation then
    plans Rotala's own route (FR-26); only text edits answer 503 (UC-05 E2)."""
    settings = Settings(
        _env_file=None,
        gemini_api_key=SecretStr(""),
        groq_api_key=SecretStr(" "),
        ors_api_key=None,
        llm_route_models=None,
    )

    gemini, groq, ors = missing_key_warnings(settings)

    assert gemini == "GEMINI_API_KEY is not set: every LLM call to Gemini fails"
    assert groq == (
        "GROQ_API_KEY is not set: every LLM call to Groq fails"
        "; every new route is Rotala's own, without explanations"
        "; every text edit answers 503"
    )
    assert ors.startswith("ORS_API_KEY")


@pytest.mark.parametrize(
    ("missing", "model"),
    [
        ("gemini_api_key", "gemini/gemini-3.5-flash-lite"),
        ("groq_api_key", "groq/openai/gpt-oss-120b"),
    ],
)
def test_own_route_note_follows_the_configured_route_chain(missing: str, model: str) -> None:
    """With LLM_ROUTE_MODELS on one provider, its missing key alone leaves generation without an
    LLM. Text edits have their own chain and still reach the other provider."""
    keys = {
        "gemini_api_key": SecretStr("g"),
        "groq_api_key": SecretStr("q"),
        "ors_api_key": SecretStr("o"),
        missing: None,
    }
    settings = Settings(_env_file=None, llm_route_models=(model,), **keys)

    (warning,) = missing_key_warnings(settings)

    assert warning.startswith(missing.upper())
    assert warning.endswith(" fails; every new route is Rotala's own, without explanations")


@pytest.mark.parametrize("missing", ["gemini_api_key", "groq_api_key"])
def test_no_note_while_one_provider_of_each_chain_has_a_key(missing: str) -> None:
    keys = {
        "gemini_api_key": SecretStr("g"),
        "groq_api_key": SecretStr("q"),
        "ors_api_key": SecretStr("o"),
        missing: None,
    }
    settings = Settings(_env_file=None, llm_route_models=None, **keys)

    (warning,) = missing_key_warnings(settings)

    assert warning.startswith(missing.upper())
    assert ";" not in warning


def test_a_level_set_on_purpose_is_kept(settings: Settings) -> None:
    logger = logging.getLogger("app")
    before = logger.level
    try:
        logger.setLevel(logging.WARNING)
        create_app(settings)
        assert logger.level == logging.WARNING
    finally:
        logger.setLevel(before)


def test_repeated_app_creation_adds_one_handler(settings: Settings) -> None:
    create_app(settings)
    create_app(settings)

    assert len(logging.getLogger("app").handlers) == 1


def test_no_warning_when_every_key_is_set() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_key=SecretStr("g-secret-value"),
        groq_api_key=SecretStr("q-secret-value"),
        ors_api_key=SecretStr("o-secret-value"),
    )

    assert missing_key_warnings(settings) == []


def test_startup_logs_the_warnings_without_key_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = Settings(
        _env_file=None, gemini_api_key=SecretStr("g-secret-value"), groq_api_key=None
    )

    with caplog.at_level(logging.WARNING, logger="app"):
        create_app(settings)

    text = caplog.text
    assert "GROQ_API_KEY" in text
    assert "GEMINI_API_KEY" not in text
    assert "secret-value" not in text


def test_docker_image_turns_off_uvicorn_access_log() -> None:
    """The request log replaces Uvicorn's, which writes query strings and client addresses."""
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    (cmd,) = [line for line in dockerfile.splitlines() if line.startswith("CMD ")]

    assert "uvicorn app.main:app" in cmd
    assert "--no-access-log" in cmd


PREFIXES = frozenset({"", "/api/v1"})


class _Route:
    def __init__(self, path: str) -> None:
        self.path = path


@pytest.mark.parametrize(
    ("path", "route", "expected"),
    [
        ("/api/v1/routes/abc", "/routes/{route_id}", "/api/v1/routes/{route_id}"),
        ("/api/v1/routes", "/routes", "/api/v1/routes"),
        ("/api/v1/routes/", "/routes/", "/api/v1/routes/"),
        ("/health", "/health", "/health"),
        ("/short", "/a/b/{c}", "/a/b/{c}"),  # never a prefix longer than the request
        # An unknown prefix is never copied from the request: it may hold a value.
        ("/users/alice/routes/abc", "/routes/{route_id}", "/routes/{route_id}"),
        ("/api/v1", "", "/api/v1"),  # an empty route path under a prefix
        ("/", "", "/"),
        ("/no-route", None, "(no route)"),
    ],
)
def test_route_template(path: str, route: str | None, expected: str) -> None:
    scope = {"path": path, "route": None if route is None else _Route(route)}

    assert route_template(scope, PREFIXES) == expected
