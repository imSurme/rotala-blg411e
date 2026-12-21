"""Edits of a public-transport route never call Google while they hold the route's row lock
(CR-16 Stage 2, FR-69, NFR-04; review of PR #230).

The edit refines its legs only with Google answers already in the transit cache; the transit
endpoint, which commits before it asks, fetches the rest.
"""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import ScriptedLLM, offline, use_llm
from tests.integration.backend.saved_routes.route_data import visit
from tests.integration.backend.text_edits import test_smart_assistant_api as smart
from tests.integration.backend.text_edits.test_smart_assistant_api import make_trip, send

from app.models import Route, User
from app.transit import service as transit_service

pytestmark = pytest.mark.integration

# The smart assistant API tests' fixtures: the same clock, users and places.
_today = smart._today
app = smart.app
headers = smart.headers
places = smart.places
traveler = smart.traveler


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    """A Google Routes key is set, so only `cached_only` keeps the edit off the network."""
    return offline(api_settings).model_copy(
        update={"google_routes_api_key": SecretStr("test-key-not-used")}
    )


@pytest.fixture
def google(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Records, for each call to Google, the locks this session holds on `routes`."""
    seen: list[list[str]] = []

    class Recording:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

        def transit(self, *_: Any, **__: Any) -> None:
            modes = db_session.execute(
                text(
                    "SELECT mode FROM pg_locks WHERE pid = pg_backend_pid() "
                    "AND relation = 'routes'::regclass"
                )
            ).scalars()
            seen.append(sorted(modes))
            return None

    monkeypatch.setattr(transit_service, "GoogleRoutesClient", Recording)
    monkeypatch.setattr(transit_service, "_CALLS", transit_service.TransitCalls())
    monkeypatch.setattr(transit_service, "_CACHE", transit_service.TransitCache())
    return seen


def _transit_route(db: Session, user: User, places: dict[str, int]) -> Route:
    route = make_trip(
        db,
        user,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["camlica"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
    )
    db.execute(
        text(
            'UPDATE routes SET constraints = constraints || \'{"transport_mode": "transit"}\' '
            "WHERE id = :id"
        ),
        {"id": route.id},
    )
    db.flush()
    db.refresh(route)
    return route


def test_a_manual_edit_of_a_transit_route_does_not_call_google(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
    google: list[list[str]],
) -> None:
    route = _transit_route(db_session, traveler, places)

    moved = api_client.post(
        f"/api/v1/routes/{route.id}/visits/{places['topkapi']}/move",
        json={"version": route.version, "direction": "down"},
        headers=headers,
    )

    assert moved.status_code == 200, moved.text
    assert google == []


def test_a_text_edit_of_a_transit_route_does_not_call_google(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    places: dict[str, int],
    google: list[list[str]],
) -> None:
    route = _transit_route(db_session, traveler, places)
    use_llm(
        app,
        ScriptedLLM(
            json.dumps(
                {"kind": "changes", "changes": [{"type": "set_day_hours", "start_time": "10:00"}]}
            )
        ),
    )

    response = send(api_client, route, headers, "Güne 10:00'da başla")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "applied"
    assert google == []
