"""The real API and database for `real_api.spec.ts`, with a scripted LLM and no routing service.

Everything else is Rotala as it runs: accounts, generation, validation, repair, manual and text
edits, versions and storage. Only `litellm.completion` is replaced, so the run is deterministic and
free, and travel times are straight-line estimates (no OpenRouteService key); there are no public
transport suggestions (no Google Routes key). The database is one of its own, created and loaded
here, so no other data is touched.

Run from the repository root (README.md in this folder):
    docker compose up -d db
    uv run python tests/e2e/api_with_scripted_llm.py
"""

import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
DATABASE_URL = os.environ.get(
    "E2E_DATABASE_URL", "postgresql+psycopg://rotala:rotala@localhost:5432/rotala_e2e_test"
)


def _create_database() -> None:
    """An empty, migrated database with the project's places; the old one is dropped."""
    url = make_url(DATABASE_URL)
    if url.host not in {"localhost", "127.0.0.1"} or not re.fullmatch(
        r"[a-z0-9_]+_test", url.database or ""
    ):
        raise SystemExit("E2E_DATABASE_URL must be a local database whose name ends in _test")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    command.upgrade(Config(str(ROOT / "backend" / "alembic.ini")), "head")

    from data.scripts.load_places import run_load_pipeline

    run_load_pipeline(ROOT / "data" / "processed" / "cleaned_places.json")


def _route(data: dict[str, Any]) -> dict[str, Any]:
    """Three places a day, the required ones first, as a valid route answer."""
    required = data["trip"].get("required_ids") or []
    ids = required + [c["id"] for c in data["candidates"] if c["id"] not in required]
    count = len(data["trip"]["days"])
    return {
        "days": [
            {
                "day_number": day + 1,
                "stops": [
                    {"place_id": place, "explanation": "Chosen for your interests."}
                    for place in ids[day : count * 3 : count]
                ],
            }
            for day in range(count)
        ]
    }


def _edit(data: dict[str, Any]) -> dict[str, Any]:
    """The answer to the sentences `real_api.spec.ts` sends; anything else is unsupported."""
    if "question" in data:
        amount = re.sub(r"\D", "", data["answer"])
        return {"kind": "changes", "changes": [{"type": "set_budget", "amount_try": int(amount)}]}
    request = data["request"]
    if match := re.fullmatch(r"Walk at most (\d+) minutes", request):
        return {
            "kind": "changes",
            "changes": [{"type": "set_max_walking", "minutes": int(match[1])}],
        }
    if match := re.fullmatch(r"Add (.+)", request):
        return {"kind": "changes", "changes": [{"type": "add_place", "place_name": match[1]}]}
    if request == "Change my budget":
        return {
            "kind": "clarify",
            "question": "What should the new budget be?",
            "options": ["20000 TL", "30000 TL"],
        }
    return {"kind": "unsupported"}


TURKISH_REASON = "İlgi alanlarına göre seçildi."


def _translate(data: dict[str, Any]) -> dict[str, Any]:
    """Every explanation in Turkish: `_route` gives all of them the same text (CR-26)."""
    return {
        "translations": [
            {"id": item["id"], "text": TURKISH_REASON} for item in data["explanations"]
        ]
    }


def completion(**request: Any) -> SimpleNamespace:
    """Stands in for `litellm.completion`."""
    data = json.loads(request["messages"][1]["content"])
    # An edit prompt has the stored route; since CR-16 it may carry candidates too.
    answer = _translate if "explanations" in data else _edit if "route" in data else _route
    content = json.dumps(answer(data))
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
    )


def e2e_settings() -> Any:
    """The app's settings with every outside provider off (routing, LLMs, transit)."""
    from app.core.config import Settings

    return Settings().model_copy(
        update={
            "ors_api_key": None,
            "gemini_api_key": None,
            "groq_api_key": None,
            "google_routes_api_key": None,
        }
    )


def main() -> None:
    os.environ["DATABASE_URL"] = DATABASE_URL  # read by the settings, Alembic and the loader
    _create_database()

    from app.generation.service import get_route_completion
    from app.main import create_app

    app = create_app(e2e_settings())
    app.dependency_overrides[get_route_completion] = lambda: completion
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
