"""Generation and every edit count the configured extra minutes of a car ride (CR-08, #166).

FR-33 and FR-36 through the API: each test runs with 0 and 10 minutes. The travel-time cache keeps
the routing service's own times (FR-31), and a stored route changes only when it is edited.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import move_visit, ok, warnings_by_place
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit
from tests.unit.backend.edit_cases import budget, changes, days, remove

from app.core.config import Settings
from app.models import TravelTime, User
from app.route_engine.validate import TripRules
from app.text_edits import apply as apply_module
from app.text_edits import regenerate as regenerate_module

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
NOW = datetime(2026, 12, 18, 9, tzinfo=UTC)
HOTEL = ("Hotel", 41.01, 28.95)
TRIP = {
    "start_date": "2026-12-26",
    "day_count": 1,
    "budget_try": "15000.00",
    "budget_level": "mid_range",
    "pace": "relaxed",
    "visitor_type": "foreign",
    "interests": ["museum"],
    "accommodation": {"name": HOTEL[0], "lat": HOTEL[1], "lon": HOTEL[2]},
}
# The estimated legs with the straight-line values of `api_settings`, without the extra minutes
WALK_TO_FIRST = 11
DRIVE_TO_SECOND = 9
DRIVE_TO_SECOND_SECONDS = 536
DRIVE_TO_FAR = 26

both_values = pytest.mark.parametrize("extra", [0, 10])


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
    return make_user("car-ride-test@example.com")


@pytest.fixture
def headers(traveler: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(traveler.id)}"}


@pytest.fixture
def pair(db_session: Session) -> tuple[int, int]:
    """A place to walk to from the hotel and one that is too far to walk to from there."""
    return (
        add_place(db_session, "First museum", lat=HOTEL[1], lon=28.95417),
        add_place(db_session, "Second museum", lat=HOTEL[1], lon=28.96836),
    )


def set_extra_minutes(app: FastAPI, minutes: int) -> None:
    """The setting as an administrator changes it: the API starts again with a new value."""
    app.state.settings = app.state.settings.model_copy(update={"car_ride_extra_minutes": minutes})


def legs(body: dict[str, Any], day: int = 1) -> list[tuple[int, str, int]]:
    return [
        (stop["place_id"], stop["travel_mode"], stop["travel_minutes_from_previous"])
        for stop in body["route"]["days"][day - 1]["stops"]
        if stop["kind"] == "visit"
    ]


def assert_total_is_the_sum_of_the_legs(body: dict[str, Any]) -> None:
    numbers = range(1, len(body["route"]["days"]) + 1)
    assert body["route"]["total_travel_minutes"] == sum(
        minutes for number in numbers for _, _, minutes in legs(body, number)
    )


def driving_cache(db: Session) -> dict[tuple[int, int], tuple[int, str]]:
    rows = db.execute(
        select(
            TravelTime.origin_place_id,
            TravelTime.destination_place_id,
            TravelTime.duration_seconds,
            TravelTime.source,
        ).where(TravelTime.mode == "driving")
    )
    return {(row[0], row[1]): (row[2], row[3]) for row in rows}


def record_minutes(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType, *names: str
) -> dict[str, set[int]]:
    """The extra minutes in the rules that each named function of `module` is called with."""
    seen: dict[str, set[int]] = {name: set() for name in names}

    def recorded(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            rules = next(a for a in (*args, *kwargs.values()) if isinstance(a, TripRules))
            seen[name].add(rules.times.car_ride_minutes)
            return real(*args, **kwargs)

        return call

    for name in names:
        monkeypatch.setattr(module, name, recorded(name, getattr(module, name)))
    return seen


@both_values
@pytest.mark.parametrize("own_ordering", [False, True], ids=["scripted", "deterministic"])
def test_generation_counts_the_extra_minutes(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    pair: tuple[int, int],
    own_ordering: bool,
    extra: int,
) -> None:
    """The car ride is longer and still an estimate; the walk and the cached time are not."""
    set_extra_minutes(app, extra)
    use_llm(app, ScriptedLLM("not JSON" if own_ordering else answer(pair)))

    response = api_client.post(ROUTES, headers=headers, json=TRIP)

    assert response.status_code == 201, response.text
    body = response.json()
    assert legs(body) == [
        (pair[0], "walking", WALK_TO_FIRST),
        (pair[1], "driving", DRIVE_TO_SECOND + extra),
    ]
    assert_total_is_the_sum_of_the_legs(body)
    assert "TRAVEL_ESTIMATED" in warnings_by_place(body)[pair[1]]
    assert driving_cache(db_session)[pair] == (DRIVE_TO_SECOND_SECONDS, "straight_line")


@both_values
def test_repeated_manual_moves_never_add_the_minutes_again(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    extra: int,
) -> None:
    """The traveler's order stays (FR-53), the same order gives the same route, and the routing
    service's times stay in the cache as they are (FR-31)."""
    set_extra_minutes(app, extra)
    first, second = pair
    for origin, destination in (pair, (second, first)):
        for mode, seconds in (("walking", 2400), ("driving", 721)):
            db_session.add(
                TravelTime(
                    origin_place_id=origin,
                    destination_place_id=destination,
                    mode=mode,
                    duration_seconds=seconds,
                    distance_meters=2000,
                    source="ors",
                )
            )
    db_session.flush()
    route = store_route(db_session, traveler, [[visit(p) for p in pair]], accommodation=HOTEL)
    version = route.version
    plans: dict[tuple[int, ...], dict[str, Any]] = {}

    for order in [(second, first), (first, second)] * 3:
        body = ok(move_visit(api_client, route.id, order[0], "up", version, headers))
        version = body["version"]

        assert tuple(place for place, _, _ in legs(body)) == order
        assert legs(body)[1] == (order[1], "driving", 13 + extra)  # 721 s is 13 minutes
        assert plans.setdefault(order, body["route"]) == body["route"]
        assert_total_is_the_sum_of_the_legs(body)

    assert driving_cache(db_session) == {pair: (721, "ors"), (second, first): (721, "ors")}


@both_values
def test_a_direct_text_edit_counts_the_extra_minutes_in_every_step(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    monkeypatch: pytest.MonkeyPatch,
    extra: int,
) -> None:
    """Reordering, validation and repair get the minutes too. The stored legs alone would not show
    it: the last step, shared with the manual edits, reads the setting itself."""
    set_extra_minutes(app, extra)
    third = add_place(db_session, "Third museum", lat=HOTEL[1], lon=28.975)
    route = store_route(
        db_session,
        traveler,
        [[visit(pair[0], "5000.00"), visit(pair[1], "0.00"), visit(third, "0.00")]],
        constraints={"required_place_ids": list(pair)},
        accommodation=HOTEL,
    )
    seen = record_minutes(
        monkeypatch, apply_module, "reorder_day", "validate_route", "repair_route"
    )
    use_llm(app, ScriptedLLM(json.dumps(changes(budget(3000), remove("Third museum")))))

    body = ok(
        api_client.post(
            f"{ROUTES}/{route.id}/text-edits",
            headers=headers,
            json={
                "version": route.version,
                "text": "Remove Third museum and lower the budget to 3000 TL",
            },
        )
    )

    assert body["status"] == "applied"
    assert seen == {"reorder_day": {extra}, "validate_route": {extra}, "repair_route": {extra}}
    assert legs(body["route"]) == [
        (pair[0], "walking", WALK_TO_FIRST),
        (pair[1], "driving", DRIVE_TO_SECOND + extra),
    ]
    assert_total_is_the_sum_of_the_legs(body["route"])


@both_values
def test_a_regenerating_text_edit_counts_the_extra_minutes(
    app: FastAPI,
    api_client: TestClient,
    db_session: Session,
    traveler: User,
    headers: dict[str, str],
    pair: tuple[int, int],
    monkeypatch: pytest.MonkeyPatch,
    extra: int,
) -> None:
    """Also on the leg from the accommodation, which day 2 starts with."""
    set_extra_minutes(app, extra)
    far = add_place(db_session, "Museum for the extra day", lat=HOTEL[1], lon=28.99)
    route = store_route(db_session, traveler, [[visit(p) for p in pair]], accommodation=HOTEL)
    seen = record_minutes(monkeypatch, regenerate_module, "repair_or_own_route")
    use_llm(app, ScriptedLLM(json.dumps(changes(days(2))), answer(pair, [far])))

    body = ok(
        api_client.post(
            f"{ROUTES}/{route.id}/text-edits",
            headers=headers,
            json={"version": route.version, "text": "Make it two days"},
        )
    )

    assert body["status"] == "applied"
    assert seen == {"repair_or_own_route": {extra}}
    assert legs(body["route"], 1) == [
        (pair[0], "walking", WALK_TO_FIRST),
        (pair[1], "driving", DRIVE_TO_SECOND + extra),
    ]
    assert legs(body["route"], 2) == [(far, "driving", DRIVE_TO_FAR + extra)]
    assert_total_is_the_sum_of_the_legs(body["route"])


def test_a_stored_route_gets_a_changed_value_only_when_it_is_edited(
    app: FastAPI,
    api_client: TestClient,
    headers: dict[str, str],
    pair: tuple[int, int],
) -> None:
    """Opening, saving and renaming keep the stored plan (FR-59 to FR-61); a move recalculates."""
    first, second = pair
    use_llm(app, ScriptedLLM(answer(pair)))
    response = api_client.post(ROUTES, headers=headers, json=TRIP)
    assert response.status_code == 201, response.text
    draft = response.json()
    url = f"{ROUTES}/{draft['id']}"

    set_extra_minutes(app, 10)

    assert ok(api_client.get(url, headers=headers)) == draft
    version = draft["version"]
    for title in ("My trip", "My renamed trip"):
        titled = ok(
            api_client.patch(url, headers=headers, json={"title": title, "version": version})
        )
        version = titled["version"]
        assert titled["status"] == "saved"
        assert titled["route"] == draft["route"]
        assert titled["day_totals"] == draft["day_totals"]
    assert legs(draft)[1] == (second, "driving", DRIVE_TO_SECOND)

    moved = ok(move_visit(api_client, draft["id"], second, "up", version, headers))
    edited = ok(move_visit(api_client, draft["id"], second, "down", moved["version"], headers))

    assert legs(edited) == [
        (first, "walking", WALK_TO_FIRST),
        (second, "driving", DRIVE_TO_SECOND + 10),
    ]
    assert edited["route"]["total_travel_minutes"] == draft["route"]["total_travel_minutes"] + 10
