"""The API description the frontend's types are generated from (WBS-10.2, #99, R-05).

`frontend/src/api/openapi.json` is committed, and `frontend/src/api/schema.d.ts` is generated
from it. This test fails in CI when the backend's schema changes and the file is not
regenerated, for example when a field of `TripRequest` is renamed.
"""

import json
from pathlib import Path

import pytest

from scripts.export_openapi import COMMITTED_DESCRIPTION, main, openapi_text

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_the_committed_description_is_the_frontends_copy() -> None:
    assert REPO_ROOT / "frontend" / "src" / "api" / "openapi.json" == COMMITTED_DESCRIPTION


def test_the_committed_description_matches_the_api() -> None:
    committed = COMMITTED_DESCRIPTION.read_text(encoding="utf-8")

    assert committed == openapi_text(), (
        "frontend/src/api/openapi.json is out of date: run `npm run api-types` in frontend/ "
        "and commit both generated files (CONTRIBUTING §2)"
    )


def test_the_description_has_the_trip_request() -> None:
    schemas = json.loads(openapi_text())["components"]["schemas"]

    assert "TripRequest" in schemas  # the frontend's request body type (trips.ts)


def test_the_export_needs_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing listens on port 1, so any database connection would fail.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:none@127.0.0.1:1/none")

    assert "/api/v1/routes" in json.loads(openapi_text())["paths"]


def test_the_environment_does_not_change_the_export(monkeypatch: pytest.MonkeyPatch) -> None:
    # A developer's shell must not make the committed file differ from CI's export.
    expected = openapi_text()
    monkeypatch.setenv("APP_NAME", "Somebody's preview")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)

    assert openapi_text() == expected


def test_main_writes_indented_json_with_lf_line_endings(tmp_path: Path) -> None:
    output = tmp_path / "openapi.json"

    assert main([str(output)]) == 0
    written = output.read_bytes()
    assert written.endswith(b"}\n")
    assert b"\r\n" not in written
    assert written.decode("utf-8") == openapi_text()
    assert written.startswith(b'{\n  "openapi": ')
