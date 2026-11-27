"""Travel times of an edit (WBS-7.1, #73): estimates, requests and the accommodation.

- FR-32, UC-06 E2: when the routing service fails or cannot route a pair, the edit is still
  stored once, with `TRAVEL_ESTIMATED` at each estimated leg.
- NFR-03 (measured in WBS-10.3): with every leg between places cached, an edit sends no routing
  request; legs from the accommodation are never cached (DatabaseSchema §3.4), so an edit of a
  route with one sends exactly one request per mode.
- NFR-15: the accommodation never appears in the logs.
"""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    ACCOMMODATION,
    PLACES,
    ROUTE_PLACES,
    ROUTES,
    WALKING_LIMIT,
    FakeOrs,
    assert_day_plan,
    cache_travel_times,
    move_visit,
    ok,
    snapshot,
    stop_of,
    store_elena_route,
    visits,
    warnings_by_place,
)

from app.models import Route
from app.route_engine.distance import Coordinate, OrsUnavailableError, straight_line_estimate

pytestmark = pytest.mark.integration


def estimated_visits(body: dict[str, Any]) -> set[int | None]:
    return {
        place for place, codes in warnings_by_place(body).items() if "TRAVEL_ESTIMATED" in codes
    }


def estimated_leg(a: str, b: str) -> tuple[int, str]:
    """The straight-line leg from place `a` to `b` (Q-22), walked up to Elena's limit (FR-33)."""
    start = Coordinate(PLACES[a].lat, PLACES[a].lon)
    end = Coordinate(PLACES[b].lat, PLACES[b].lon)
    walking = straight_line_estimate(start, end, "walking")
    if walking.minutes <= WALKING_LIMIT:
        return walking.minutes, "walking"
    return straight_line_estimate(start, end, "driving").minutes, "driving"


def leg(body: dict[str, Any], place_id: int) -> tuple[int, str]:
    stop = stop_of(body, place_id)[1]
    return stop["travel_minutes_from_previous"], stop["travel_mode"]


def test_an_edit_is_stored_once_when_the_routing_service_fails(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    fake_ors: FakeOrs,
) -> None:
    fake_ors.fail_with = OrsUnavailableError("HTTP 503")

    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    p = places
    assert fake_ors.calls  # the service was asked
    assert body["version"] == 2
    assert snapshot(db_session, route.id)["route"]["version"] == 2
    assert visits(body) == [
        [p["topkapi"], p["hagia_sophia"], p["hammam"]],
        [p["spice_bazaar"], p["archaeology"]],
        [p["galata"]],
    ]
    # Every leg (none to a day's first visit without an accommodation) is a straight-line one.
    assert estimated_visits(body) == {p["hagia_sophia"], p["hammam"], p["archaeology"]}
    for before, after in [
        ("topkapi", "hagia_sophia"),
        ("hagia_sophia", "hammam"),
        ("spice_bazaar", "archaeology"),
    ]:
        assert leg(body, p[after]) == estimated_leg(before, after), after
    assert body == ok(client.get(f"{ROUTES}/{route.id}", headers=as_elena))


def test_a_pair_the_routing_service_cannot_route_is_estimated_at_its_leg(
    client: TestClient,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    fake_ors: FakeOrs,
) -> None:
    fake_ors.unroutable = {frozenset({"spice_bazaar", "archaeology"})}

    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert body["version"] == 2
    assert visits(body)[1] == [places["spice_bazaar"], places["archaeology"]]
    assert estimated_visits(body) == {places["archaeology"]}  # the leg from the bazaar
    # About 17 minutes on foot: more than Elena's 15, so the estimate is driven.
    assert leg(body, places["archaeology"]) == estimated_leg("spice_bazaar", "archaeology")
    assert leg(body, places["archaeology"])[1] == "driving"


def test_an_edit_with_every_leg_cached_sends_no_routing_request(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
    fake_ors: FakeOrs,
) -> None:
    cache_travel_times(db_session, {key: places[key] for key in ROUTE_PLACES})

    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert fake_ors.calls == []
    assert_day_plan(body, minutes, keys)


def test_an_edit_of_a_route_with_an_accommodation_asks_once_per_mode(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    keys: dict[int, str],
    minutes: dict[int, int],
    as_elena: dict[str, str],
    fake_ors: FakeOrs,
) -> None:
    route = store_elena_route(db_session, elena, places, accommodation=ACCOMMODATION)
    cache_travel_times(db_session, {key: places[key] for key in ROUTE_PLACES})
    name, lat, lon = ACCOMMODATION

    body = ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert sorted(call["mode"] for call in fake_ors.calls) == ["driving", "walking"]
    for call in fake_ors.calls:
        assert call["payload"]["sources"] == [0]
        assert call["payload"]["locations"][0] == [lon, lat]
        # Only each day's first visit starts at the accommodation: one leg per day.
        assert len(call["payload"]["destinations"]) == 3
    assert_day_plan(body, minutes, keys, accommodation=True)
    assert body["trip"]["accommodation"] == {"name": name, "lat": lat, "lon": lon}


def test_the_accommodation_never_appears_in_the_logs(
    client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
    fake_ors: FakeOrs,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The legs between places are cached, so the request that fails, and is logged, is the one
    from the accommodation."""
    route = store_elena_route(db_session, elena, places, accommodation=ACCOMMODATION)
    cache_travel_times(db_session, {key: places[key] for key in ROUTE_PLACES})
    fake_ors.fail_with = OrsUnavailableError("timed out")
    name, lat, lon = ACCOMMODATION
    caplog.set_level(logging.DEBUG)

    ok(move_visit(client, route.id, places["spice_bazaar"], "up", 1, as_elena))

    assert fake_ors.calls
    assert all(call["payload"]["sources"] == [0] for call in fake_ors.calls)  # the accommodation
    assert caplog.records  # the fallback was logged
    for secret in (name, str(lat), str(lon)):
        assert secret not in caplog.text
