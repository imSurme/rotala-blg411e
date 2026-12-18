"""Route planning and edits use the configured BR-11 fallback (FR-32, #153)."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import move_visit, ok, warnings_by_place
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit
from tests.unit.backend.edit_cases import budget, changes, days

from app.core.config import Settings
from app.models import TravelTime, User
from app.route_engine.repair import Repair
from app.route_engine.validate import PlaceData, Validation
from app.text_edits import apply as apply_module
from app.text_edits import regenerate as regenerate_module

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
NOW = datetime(2026, 12, 18, 9, tzinfo=UTC)
HOTEL = ("Hotel", 41.01, 28.95)


@pytest.fixture
def api_settings(api_settings: Settings) -> Settings:
    return api_settings.model_copy(
        update={
            "ors_api_key": None,
            "walking_limit_minutes": 20,
            "straight_line_detour": 1.5,
            "straight_line_walking_kmh": 3.0,
            "straight_line_driving_kmh": 12.0,
        }
    )


@pytest.fixture
def app(api_app: FastAPI, db_session: Session, set_clock: Callable[[datetime], None]) -> FastAPI:
    set_clock(NOW)
    share_sessions(api_app, db_session)
    return api_app


@pytest.fixture
def traveler(make_user: Callable[..., User]) -> User:
    return make_user("speed-test@example.com")


@pytest.fixture
def headers(traveler: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(traveler.id)}"}


@pytest.fixture
def pair(db_session: Session) -> tuple[int, int]:
    # About 350 m from the hotel to the first place, then 1,191 m to the second.
    return (
        add_place(db_session, "First museum", lat=HOTEL[1], lon=28.95417),
        add_place(db_session, "Second museum", lat=HOTEL[1], lon=28.96836),
    )


def assert_legs(body: dict[str, Any], pair: tuple[int, int], *, second_minutes: int = 9) -> None:
    visits = [stop for stop in body["route"]["days"][0]["stops"] if stop["kind"] == "visit"]
    assert [s["place_id"] for s in visits] == list(pair)
    assert [(s["travel_mode"], s["travel_minutes_from_previous"]) for s in visits] == [
        ("walking", 11),
        ("driving", second_minutes),
    ]
    warnings = warnings_by_place(body)
    assert "TRAVEL_ESTIMATED" in warnings[pair[0]]
    assert ("TRAVEL_ESTIMATED" in warnings.get(pair[1], set())) == (second_minutes == 9)


def assert_matrix(data: PlaceData, pair: tuple[int, int]) -> None:
    first = pair[0]
    # The exact distance checks the detour independently of duration. Both mode durations
    # are checked before timeline mode selection can hide an ignored speed.
    legs = (
        data.travel.walking_from_start[first],
        data.travel.driving_from_start[first],
        data.travel.walking[pair],
        data.travel.driving[pair],
    )
    assert [(leg.distance_meters, leg.duration_seconds, leg.source) for leg in legs] == [
        (525, 630, "straight_line"),
        (525, 157, "straight_line"),
        (1786, 2143, "straight_line"),
        (1786, 536, "straight_line"),
    ]


@pytest.mark.parametrize("own_ordering", [False, True], ids=["scripted", "deterministic"])
def test_generation_uses_configured_straight_line_values(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    pair: tuple[int, int],
    own_ordering: bool,
) -> None:
    use_llm(app, ScriptedLLM("not JSON" if own_ordering else answer(pair)))

    response = api_client.post(
        ROUTES,
        headers=headers,
        json={
            "start_date": "2026-12-26",
            "day_count": 1,
            "budget_try": "15000.00",
            "budget_level": "mid_range",
            "pace": "relaxed",
            "visitor_type": "foreign",
            "interests": ["museum"],
            "accommodation": {"name": HOTEL[0], "lat": HOTEL[1], "lon": HOTEL[2]},
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert ("EXPLANATIONS_UNAVAILABLE" in {w["code"] for w in body["route"]["warnings"]}) == (
        own_ordering
    )
    assert_legs(body, pair)


@pytest.mark.parametrize("cached_source", ["straight_line", "ors"])
def test_manual_move_refreshes_estimates_and_preserves_cached_ors(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    cached_source: str,
) -> None:
    route = store_route(
        db_session, traveler, [[visit(p) for p in reversed(pair)]], accommodation=HOTEL
    )
    cache_key = (*pair, "driving")
    db_session.add(
        TravelTime(
            origin_place_id=pair[0],
            destination_place_id=pair[1],
            mode="driving",
            duration_seconds=721,
            distance_meters=2000,
            source=cached_source,
        )
    )
    db_session.flush()

    body = ok(move_visit(api_client, route.id, pair[0], "up", route.version, headers))

    assert_legs(body, pair, second_minutes=13 if cached_source == "ors" else 9)
    assert body == ok(api_client.get(f"{ROUTES}/{route.id}", headers=headers))
    row = db_session.get(TravelTime, cache_key, populate_existing=True)
    assert row is not None
    assert (row.duration_seconds, row.distance_meters, row.source) == (
        (721, 2000, "ors") if cached_source == "ors" else (536, 1786, "straight_line")
    )


def test_direct_text_edit_uses_settings_in_validation_and_repair(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = add_place(db_session, "Spare museum", lat=HOTEL[1], lon=28.96)
    route = store_route(
        db_session,
        traveler,
        [[visit(pair[0], "5000.00"), visit(pair[1], "0.00")]],
        constraints={"required_place_ids": list(pair)},
        accommodation=HOTEL,
    )
    validation_data: list[PlaceData] = []
    repair_data: list[PlaceData] = []
    validate = apply_module.validate_route
    repair = apply_module.repair_route

    def record_validation(visits: list[list[int]], data: PlaceData, *args: Any) -> Validation:
        validation_data.append(data)
        return validate(visits, data, *args)

    def record_repair(
        visits: list[list[int]], data: PlaceData, *args: Any, **kwargs: Any
    ) -> Repair:
        repair_data.append(data)
        return repair(visits, data, *args, **kwargs)

    monkeypatch.setattr(apply_module, "validate_route", record_validation)
    monkeypatch.setattr(apply_module, "repair_route", record_repair)
    script = ScriptedLLM(json.dumps(changes(budget(3000))))
    use_llm(app, script)

    body = ok(
        api_client.post(
            f"{ROUTES}/{route.id}/text-edits",
            headers=headers,
            json={"version": route.version, "text": "Lower the budget to 3000 TL"},
        )
    )

    assert body["status"] == "applied"
    assert len(script.calls) == 1
    assert len(validation_data) == len(repair_data) == 1
    assert (pair[0], candidate) not in validation_data[0].travel.walking
    assert (pair[0], candidate) in repair_data[0].travel.walking
    assert_matrix(validation_data[0], pair)
    assert_matrix(repair_data[0], pair)
    assert_legs(body["route"], pair)


def test_regenerated_text_edit_uses_settings_in_the_separate_session(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extra = add_place(db_session, "Museum for the extra day", lat=HOTEL[1], lon=28.96)
    route = store_route(db_session, traveler, [[visit(p) for p in pair]], accommodation=HOTEL)
    loaded: list[PlaceData] = []
    load = regenerate_module.load_place_data

    def record_load(session: Session, *args: Any, **kwargs: Any) -> PlaceData:
        assert session is not db_session
        data = load(session, *args, **kwargs)
        loaded.append(data)
        return data

    monkeypatch.setattr(regenerate_module, "load_place_data", record_load)
    script = ScriptedLLM(json.dumps(changes(days(2))), answer(pair, [extra]))
    use_llm(app, script)

    body = ok(
        api_client.post(
            f"{ROUTES}/{route.id}/text-edits",
            headers=headers,
            json={"version": route.version, "text": "Make it two days"},
        )
    )

    assert body["status"] == "applied"
    assert len(script.calls) == 2
    assert len(body["route"]["route"]["days"]) == 2
    assert len(loaded) == 1
    assert_matrix(loaded[0], pair)
    assert_legs(body["route"], pair)
