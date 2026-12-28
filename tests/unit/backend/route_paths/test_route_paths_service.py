"""FR-80 (CR-20): which legs of a day are asked, how often, and what stays a straight line."""

import logging
import threading
from collections.abc import Sequence
from itertools import pairwise
from typing import Any

import pytest

from app.route_engine.distance import _SHARED_COOLDOWN, Coordinate, OrsUnavailableError
from app.route_paths.service import MAX_PATH_POINTS, PathLookup, street_paths
from app.schemas.route import RouteDay, RouteWarning

STAY = Coordinate(lat=41.00541, lon=28.97681)
PLACES = {
    1: Coordinate(lat=41.0086, lon=28.9802),
    2: Coordinate(lat=41.0256, lon=28.9742),
    3: Coordinate(lat=41.0321, lon=28.9837),
    4: Coordinate(lat=40.8763, lon=29.0909),  # Büyükada
    5: Coordinate(lat=40.9107, lon=29.0497),  # Kınalıada
    6: Coordinate(lat=40.8702, lon=29.1205),  # Büyükada, 2.6 km from 4
}
BEND = 0.0005  # the fake street bends here, beside the straight line


class FakeDirections:
    """Answers each leg with a start, a bend and an end a little beside the pins."""

    timeout = 5.0

    def __init__(self, *errors: Exception | None) -> None:
        self.errors = list(errors)
        self.calls: list[tuple[list[Coordinate], str]] = []
        self.on_call: Any = None

    def shapes(
        self, points: Sequence[Coordinate], mode: str, *, timeout: float
    ) -> list[list[tuple[float, float]]]:
        self.calls.append((list(points), mode))
        if self.on_call:
            self.on_call()
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        return [[bend(a)] for a in points[:-1]]


def bend(a: Coordinate) -> tuple[float, float]:
    return (round(a.lat + BEND, 5), round(a.lon + BEND, 5))


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def stops(*items: Any) -> RouteDay:
    """`(place, mode)` is a visit, `("stay", mode)` the accommodation, "meal" a meal break."""
    result: list[dict[str, Any]] = []
    for position, item in enumerate(items, start=1):
        stop: dict[str, Any] = {
            "position": position,
            "arrival_minute": 540 + position * 60,
            "departure_minute": 590 + position * 60,
        }
        if item == "meal":
            stop |= {"kind": "meal", "label": "Lunch"}
        else:
            place, mode = item
            stop |= (
                {"kind": "accommodation", "label": "Return to accommodation"}
                if place == "stay"
                else {"kind": "visit", "place_id": place}
            )
            if mode:
                stop |= {"travel_mode": mode, "travel_minutes_from_previous": 10}
        result.append(stop)
    return RouteDay.model_validate({"day_number": 1, "stops": result})


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def lookup(clock: Clock) -> PathLookup:
    return PathLookup(clock=clock)


def ask(
    day: RouteDay, client: Any, lookup: PathLookup, **kwargs: Any
) -> dict[int, list[tuple[float, float]]]:
    legs = street_paths(day, PLACES, client=client, lookup=lookup, **kwargs)
    return {leg.to_position: leg.path for leg in legs}


def test_one_request_has_at_most_the_50_points_the_service_takes(lookup: PathLookup) -> None:
    client = FakeDirections()
    points = [Coordinate(lat=41.0 + i / 1000, lon=28.97) for i in range(61)]
    keys: Any = [("walking", a, b) for a, b in pairwise(points)]

    assert set(lookup.find(keys, client)) == set(keys)
    assert [len(asked) for asked, _ in client.calls] == [50, 12]


def test_a_chain_of_walks_is_one_request_and_each_path_joins_its_pins(lookup: PathLookup) -> None:
    client = FakeDirections()
    day = stops((1, "walking"), "meal", (2, "walking"), (3, "walking"))

    paths = ask(day, client, lookup, accommodation=STAY)

    assert client.calls == [([STAY, PLACES[1], PLACES[2], PLACES[3]], "walking")]
    assert paths == {
        1: [(41.00541, 28.97681), bend(STAY), (41.0086, 28.9802)],
        3: [(41.0086, 28.9802), bend(PLACES[1]), (41.0256, 28.9742)],
        4: [(41.0256, 28.9742), bend(PLACES[2]), (41.0321, 28.9837)],
    }


def test_walks_and_drives_are_asked_apart(lookup: PathLookup) -> None:
    client = FakeDirections()

    paths = ask(stops((1, None), (2, "driving"), (3, "walking")), client, lookup)

    assert client.calls == [
        ([PLACES[1], PLACES[2]], "driving"),
        ([PLACES[2], PLACES[3]], "walking"),
    ]
    assert set(paths) == {2, 3}


def test_the_way_back_to_the_accommodation_and_on_from_it_has_a_path(lookup: PathLookup) -> None:
    client = FakeDirections()
    day = stops((1, "walking"), ("stay", "walking"), (2, "driving"))

    paths = ask(day, client, lookup, accommodation=STAY)

    assert client.calls == [
        ([STAY, PLACES[1], STAY], "walking"),
        ([STAY, PLACES[2]], "driving"),
    ]
    assert set(paths) == {1, 2, 3}


def test_an_estimated_leg_is_never_asked(lookup: PathLookup) -> None:
    client = FakeDirections()
    warnings = [
        RouteWarning(code="TRAVEL_ESTIMATED", day=1, position=2),
        RouteWarning(code="TRAVEL_ESTIMATED", day=2, position=3),  # another day's
        RouteWarning(code="FEE_UNKNOWN", day=1, position=3),
    ]

    paths = ask(stops((1, None), (2, "walking"), (3, "walking")), client, lookup, warnings=warnings)

    assert client.calls == [([PLACES[2], PLACES[3]], "walking")]
    assert set(paths) == {3}


def test_a_crossing_to_the_islands_is_never_asked_even_without_its_warning(
    lookup: PathLookup,
) -> None:
    client = FakeDirections()

    assert ask(stops((1, None), (4, "driving")), client, lookup) == {}
    assert ask(stops((4, None), (1, "driving")), client, lookup) == {}
    # From one island to another is a ferry too, as the page calls it (`isFerryCrossing`).
    assert ask(stops((4, None), (5, "driving")), client, lookup) == {}
    assert client.calls == []


def test_a_walk_on_one_island_is_asked(lookup: PathLookup) -> None:
    client = FakeDirections()

    assert set(ask(stops((4, None), (6, "walking")), client, lookup)) == {2}


def test_a_public_transport_leg_gets_no_car_way(lookup: PathLookup) -> None:
    # On a trip by public transport, the legs that are not walked are stored as "driving" (CR-16).
    client = FakeDirections()

    paths = ask(stops((1, None), (2, "driving"), (3, "walking")), client, lookup, transit_trip=True)

    assert [mode for _, mode in client.calls] == ["walking"]
    assert set(paths) == {3}


def test_without_a_key_every_leg_stays_straight(lookup: PathLookup) -> None:
    assert ask(stops((1, None), (2, "walking")), None, lookup) == {}


def test_a_leg_is_asked_once_also_in_another_order(lookup: PathLookup) -> None:
    client = FakeDirections()
    ask(stops((1, None), (2, "walking"), (3, "walking")), client, lookup)
    assert len(client.calls) == 1

    again = ask(stops((1, None), (2, "walking"), (3, "walking")), client, lookup)
    assert set(again) == {2, 3}
    assert len(client.calls) == 1

    ask(stops((1, None), (2, "walking"), (1, "walking")), client, lookup)
    assert client.calls[1:] == [([PLACES[2], PLACES[1]], "walking")]  # only the new direction


def test_an_answer_is_kept_for_up_to_a_day(lookup: PathLookup, clock: Clock) -> None:
    client = FakeDirections()
    day = stops((1, None), (2, "walking"))
    ask(day, client, lookup)
    clock.now += 24 * 60 * 60

    ask(day, client, lookup)

    assert len(client.calls) == 2


def test_a_leg_the_service_cannot_route_leaves_the_others_their_paths(lookup: PathLookup) -> None:
    refused = OrsUnavailableError("HTTP 404", transient=False, status=404)
    client = FakeDirections(refused, refused, None)
    day = stops((1, None), (2, "walking"), (3, "walking"))

    assert set(ask(day, client, lookup)) == {3}
    assert len(client.calls) == 3  # the chain, then each leg alone

    # The refused leg is remembered too.
    assert set(ask(day, client, lookup)) == {3}
    assert len(client.calls) == 3


@pytest.mark.parametrize(
    "error",
    [
        OrsUnavailableError("timeout"),
        OrsUnavailableError("HTTP 429", status=429),
        OrsUnavailableError("HTTP 403", transient=False, status=403),
        OrsUnavailableError("HTTP 400", transient=False, status=400),  # a wrong request of ours
        OrsUnavailableError("unexpected answer", transient=False),
    ],
)
def test_a_failure_pauses_the_paths_and_is_not_remembered(
    lookup: PathLookup, clock: Clock, error: OrsUnavailableError
) -> None:
    client = FakeDirections(error)
    day = stops((1, None), (2, "walking"), (3, "driving"))

    assert ask(day, client, lookup) == {}
    assert ask(day, client, lookup) == {}
    assert len(client.calls) == 1

    clock.now += 61
    assert set(ask(day, client, lookup)) == {2, 3}


def test_a_failure_never_pauses_the_travel_times(lookup: PathLookup) -> None:
    ask(stops((1, None), (2, "walking")), FakeDirections(OrsUnavailableError("timeout")), lookup)

    assert _SHARED_COOLDOWN.remaining() == 0


def test_the_paths_known_before_a_failure_are_still_shown(lookup: PathLookup) -> None:
    client = FakeDirections(None, OrsUnavailableError("timeout"))

    assert set(ask(stops((1, None), (2, "walking"), (3, "driving")), client, lookup)) == {2}


def test_the_process_stops_itself_at_its_limit_per_minute(clock: Clock) -> None:
    lookup = PathLookup(per_minute=1, clock=clock)
    client = FakeDirections()
    day = stops((1, None), (2, "walking"), (3, "driving"))

    assert set(ask(day, client, lookup)) == {2}
    clock.now += 61
    assert set(ask(day, client, lookup)) == {2, 3}
    assert len(client.calls) == 2


def test_the_process_stops_itself_at_its_limit_per_day(clock: Clock) -> None:
    lookup = PathLookup(per_day=1, clock=clock)
    client = FakeDirections()
    day = stops((1, None), (2, "walking"), (3, "driving"))

    ask(day, client, lookup)
    clock.now += 3600
    assert set(ask(day, client, lookup)) == {2}
    assert len(client.calls) == 1


def test_the_default_limits_stay_under_the_free_plan() -> None:
    lookup = PathLookup()

    assert lookup.per_minute < 40
    assert lookup.per_day < 2000


def test_no_request_starts_after_the_deadline(lookup: PathLookup, clock: Clock) -> None:
    client = FakeDirections()

    def slow() -> None:
        clock.now += 9

    client.on_call = slow

    assert set(ask(stops((1, None), (2, "walking"), (3, "driving")), client, lookup)) == {2}
    assert len(client.calls) == 1


def test_two_requests_at_once_ask_for_a_leg_once() -> None:
    lookup = PathLookup()
    client = FakeDirections()
    started, go_on = threading.Event(), threading.Event()

    def wait() -> None:
        started.set()
        go_on.wait(5)

    client.on_call = wait
    # Both requests have missed the memory before the first one gets its answer.
    looked, look = threading.Semaphore(0), lookup._known

    def known(keys: Any) -> Any:
        found = look(keys)
        looked.release()
        return found

    lookup._known = known  # type: ignore[method-assign]
    day = stops((1, None), (2, "walking"))
    answers: list[Any] = []
    threads = [
        threading.Thread(target=lambda: answers.append(ask(day, client, lookup))) for _ in range(2)
    ]
    threads[0].start()
    assert started.wait(5)
    threads[1].start()
    assert looked.acquire(timeout=5)
    assert looked.acquire(timeout=5)
    go_on.set()
    for thread in threads:
        thread.join(5)

    assert [set(answer) for answer in answers] == [{2}, {2}]
    assert len(client.calls) == 1


def test_a_slow_service_holds_only_a_few_requests() -> None:
    # Every waiting request keeps one of the API's threads.
    lookup = PathLookup(max_waiting=1)
    client = FakeDirections()
    started, go_on = threading.Event(), threading.Event()

    def wait() -> None:
        started.set()
        go_on.wait(5)

    client.on_call = wait
    first = threading.Thread(target=ask, args=(stops((1, None), (2, "walking")), client, lookup))
    first.start()
    assert started.wait(5)

    assert ask(stops((2, None), (3, "walking")), client, lookup) == {}  # at once, while it waits

    go_on.set()
    first.join(5)
    assert set(ask(stops((2, None), (3, "walking")), client, lookup)) == {2}


def test_a_very_long_path_is_thinned_and_keeps_its_ends(lookup: PathLookup) -> None:
    class Long(FakeDirections):
        def shapes(self, points: Any, mode: str, *, timeout: float) -> Any:
            return [[(41.0 + i / 100_000, 28.97) for i in range(5000)]]

    path = ask(stops((1, None), (2, "driving")), Long(), lookup)[2]

    assert len(path) == MAX_PATH_POINTS
    assert (path[0], path[-1]) == ((41.0086, 28.9802), (41.0256, 28.9742))


def test_no_position_is_logged(lookup: PathLookup, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    day = stops((1, "walking"), (2, "driving"))
    ask(day, FakeDirections(OrsUnavailableError("timeout")), lookup, accommodation=STAY)

    assert "timeout" in caplog.text
    assert "41.0" not in caplog.text
    assert "28.9" not in caplog.text


def test_the_sweep_of_the_paths_has_its_own_name() -> None:
    names = [thread.name for thread in threading.enumerate()]
    assert names.count("street-paths-cache-sweep") == 1
