"""Transit suggestions for the legs of a stored route (FR-69, R17 #177).

A fake client stands in for Google. Every leg between two visits is asked about; a leg without a
suggestion says why (no answer, no connection, not shorter than walking, limit reached), and the
route itself never changes.
"""

import json
import threading
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.route_engine.distance import Coordinate
from app.schemas.route import RouteDay, RouteStop
from app.schemas.transit import RouteTransit, TransitLine, TransitSuggestion
from app.transit.client import GoogleRoutesClient, TransitLimitError, TransitUnavailableError
from app.transit.service import (
    MAX_CONCURRENT_CALLS,
    MAX_DAYS_AHEAD,
    MAX_PATH_POINTS,
    TransitCache,
    TransitCalls,
    departure_time,
    get_transit_cache,
    get_transit_client,
    suggest_transit,
)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)  # a Monday
TRIP_START = date(2026, 12, 26)  # a Saturday, 12 days later

PLACES = {
    1: Coordinate(lat=41.00862, lon=28.97802),  # Ayasofya
    2: Coordinate(lat=41.02567, lon=28.97412),  # Galata Kulesi
    3: Coordinate(lat=41.03215, lon=28.98375),  # Pera Müzesi
    4: Coordinate(lat=41.03920, lon=29.00030),  # Dolmabahçe
}
STAY = Coordinate(lat=41.00540, lon=28.97680)  # a hotel in Sultanahmet
# BR-11's straight-line walking estimate (1.3 detour, 5 km/h), rounded up as the engine does.
WALK_1_TO_2 = 31
WALK_1_TO_4 = 61

T1 = TransitLine(
    name="T1",
    vehicle="TRAM",
    color="#1f5faa",
    from_stop="Gülhane",
    to_stop="Karaköy",
    stop_count=3,
    minutes=11,
    path=[(41.01262, 28.981), (41.02218, 28.97636)],
)
BY_TRAM = TransitSuggestion(minutes=26, walking_minutes=9, distance_meters=3105, lines=[T1])
ONLY_WALKING = TransitSuggestion(minutes=24, walking_minutes=24, distance_meters=1900, lines=[])


def visit(
    position: int,
    place_id: int,
    arrival: int,
    departure: int,
    travel: tuple[int, str] | None = None,
) -> RouteStop:
    minutes, mode = travel if travel is not None else (None, None)
    return RouteStop(
        position=position,
        kind="visit",
        place_id=place_id,
        arrival_minute=arrival,
        departure_minute=departure,
        travel_minutes_from_previous=minutes,
        travel_mode=mode,  # type: ignore[arg-type]
    )


def meal(position: int, arrival: int, departure: int) -> RouteStop:
    return RouteStop(
        position=position,
        kind="meal",
        label="Lunch",
        arrival_minute=arrival,
        departure_minute=departure,
    )


def day(day_number: int, *stops: RouteStop) -> RouteDay:
    return RouteDay(day_number=day_number, stops=list(stops))


def two_legs(walk_minutes: int = 40) -> RouteDay:
    """Ayasofya → (driving) Galata → (walking `walk_minutes`) Pera."""
    return day(
        1,
        visit(1, 1, 540, 600),
        visit(2, 2, 612, 672, (12, "driving")),
        visit(3, 3, 672 + walk_minutes, 750 + walk_minutes, (walk_minutes, "walking")),
    )


def one_leg(travel: tuple[int, str] = (12, "driving"), departure: int = 600) -> RouteDay:
    """Ayasofya → Galata, leaving at `departure` (10:00 Istanbul time by default)."""
    return day(1, visit(1, 1, 540, departure), visit(2, 2, departure + 60, departure + 120, travel))


Key = tuple[Coordinate, Coordinate]


class FakeTransit:
    """Answers per (origin, destination); an exception is raised, a missing pair gets `default`."""

    def __init__(
        self,
        answers: dict[Key, TransitSuggestion | Exception | None] | None = None,
        default: TransitSuggestion | Exception | None = BY_TRAM,
        block: dict[Key, threading.Event] | None = None,
    ) -> None:
        self.answers = answers or {}
        self.default = default
        self.block = block or {}
        self.calls: list[tuple[Coordinate, Coordinate, datetime]] = []
        self.timeouts: list[float] = []
        self.running = self.most_at_once = 0
        self._lock = threading.Lock()

    def transit(
        self,
        origin: Coordinate,
        destination: Coordinate,
        departure: datetime,
        *,
        timeout: float = 5.0,
    ) -> TransitSuggestion | None:
        with self._lock:
            self.calls.append((origin, destination, departure))
            self.timeouts.append(timeout)
            self.running += 1
            self.most_at_once = max(self.most_at_once, self.running)
        try:
            return self._answer(origin, destination)
        finally:
            with self._lock:
                self.running -= 1

    def _answer(self, origin: Coordinate, destination: Coordinate) -> TransitSuggestion | None:
        event = self.block.get((origin, destination))
        if event is not None:
            event.wait(5)
        answer = self.answers.get((origin, destination), self.default)
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def suggest(
    days: Sequence[RouteDay],
    client: Any,
    *,
    cache: TransitCache | None = None,
    now: datetime = NOW,
    start_date: date = TRIP_START,
    deadline_seconds: float = 8.0,
    accommodation: Coordinate | None = None,
    **extra: Any,
) -> RouteTransit:
    """`extra`: the newer arguments (`calls`, `account`, `version`, `day_start`)."""
    return suggest_transit(
        days,
        start_date,
        PLACES,
        client=client,
        cache=cache if cache is not None else TransitCache(),
        now=now,
        deadline_seconds=deadline_seconds,
        accommodation=accommodation,
        **extra,
    )


@pytest.fixture(autouse=True)
def fresh_calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[TransitCalls]:
    """Each test gets its own process-wide calls, so a pause after 429 or a daily count never
    leaks into the next test."""
    calls = TransitCalls()
    monkeypatch.setattr("app.transit.service._CALLS", calls)
    yield calls
    calls.shutdown()


def statuses(answer: RouteTransit) -> list[str]:
    return [leg.status for leg in answer.legs]


# --- Every leg is asked about ------------------------------------------------------------------


def test_every_leg_between_two_visits_is_asked_about() -> None:
    client = FakeTransit()
    answer = suggest([two_legs()], client)

    assert answer.available is True
    assert [
        (leg.day_number, leg.from_place_id, leg.to_place_id, leg.to_position, leg.status)
        for leg in answer.legs
    ] == [(1, 1, 2, 2, "suggested"), (1, 2, 3, 3, "suggested")]
    assert answer.legs[0].suggestion == BY_TRAM
    assert {(origin, destination) for origin, destination, _ in client.calls} == {
        (PLACES[1], PLACES[2]),
        (PLACES[2], PLACES[3]),
    }


def test_a_meal_between_two_visits_is_skipped() -> None:
    # A meal has no place: the leg after it starts at the last visit when the meal ends (BR-04).
    route = day(
        1,
        visit(1, 1, 540, 660),
        meal(2, 720, 780),
        visit(3, 4, 800, 860, (20, "driving")),
    )
    client = FakeTransit()
    answer = suggest([route], client)

    [leg] = answer.legs
    assert (leg.from_place_id, leg.to_place_id, leg.to_position) == (1, 4, 3)
    # The meal ends at 13:00 Istanbul time, 10:00 UTC.
    assert client.calls[0][2] == datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


def test_no_leg_crosses_days_and_without_an_accommodation_the_first_visit_has_none() -> None:
    first = day(1, visit(1, 1, 540, 600, (25, "driving")))
    second = day(2, visit(1, 3, 540, 600, (25, "driving")), visit(2, 4, 630, 700, (25, "driving")))
    client = FakeTransit()
    answer = suggest([first, second], client)

    assert [(leg.day_number, leg.from_place_id, leg.to_place_id) for leg in answer.legs] == [
        (2, 3, 4)
    ]
    # Day 2 is 27 Dec; leaving Pera at 10:00 Istanbul time.
    assert client.calls[0][2] == datetime(2026, 12, 27, 7, 0, tzinfo=UTC)


def test_the_leg_from_the_accommodation_is_asked_about_too() -> None:
    # PO decision 18 Dec: the accommodation may go to Google, so the first leg gets a suggestion.
    route = day(1, visit(1, 1, 565, 625, (25, "driving")), visit(2, 2, 650, 705, (25, "driving")))
    client = FakeTransit()
    answer = suggest([route], client, accommodation=STAY)

    assert [(leg.from_place_id, leg.to_place_id, leg.to_position) for leg in answer.legs] == [
        (None, 1, 1),
        (1, 2, 2),
    ]
    # The legs are asked at the same time, so the calls come in any order.
    [from_stay] = [call for call in client.calls if call[0] == STAY]
    assert len(client.calls) == 2
    # It leaves when the day starts, 09:00 Istanbul time.
    assert from_stay[2] == datetime(2026, 12, 26, 6, 0, tzinfo=UTC)


# --- A leg without a suggestion says why --------------------------------------------------------


def test_a_walking_leg_whose_transit_is_not_shorter_than_the_walk() -> None:
    # The planned walk of 18 min against 26 min by tram.
    answer = suggest([two_legs(walk_minutes=18)], FakeTransit())

    assert statuses(answer) == ["suggested", "walking_shorter"]
    assert answer.legs[1].suggestion is None


def test_a_walking_leg_whose_transit_is_shorter_gets_the_suggestion() -> None:
    answer = suggest([two_legs(walk_minutes=27)], FakeTransit())

    assert statuses(answer) == ["suggested", "suggested"]


def test_as_long_as_the_walk_is_not_shorter() -> None:
    answer = suggest([two_legs(walk_minutes=26)], FakeTransit())

    assert statuses(answer)[1] == "walking_shorter"


def test_a_driving_leg_gets_any_suggestion_with_a_ride() -> None:
    # The engine drives because the walk is too long, so transit is the choice without a car,
    # however its time compares with BR-11's straight-line walk (31 min here).
    long = BY_TRAM.model_copy(update={"minutes": WALK_1_TO_2 + 20})

    assert statuses(suggest([one_leg()], FakeTransit(default=long))) == ["suggested"]


def test_a_route_without_a_transit_step_is_not_shorter_than_walking() -> None:
    # Google answers a transit request with a walk when walking is best.
    answer = suggest([one_leg()], FakeTransit(default=ONLY_WALKING))

    assert statuses(answer) == ["walking_shorter"]
    assert answer.legs[0].suggestion is None


def test_no_transit_route_is_no_transit() -> None:
    answer = suggest([one_leg()], FakeTransit(default=None))

    assert answer.available is True
    assert statuses(answer) == ["no_transit"]
    assert answer.legs[0].suggestion is None


def test_googles_limit_is_limit_reached() -> None:
    answer = suggest([one_leg()], FakeTransit(default=TransitLimitError("HTTP 429")))

    assert statuses(answer) == ["limit_reached"]
    assert answer.legs[0].suggestion is None


def test_a_failed_leg_is_unavailable_and_the_others_still_get_theirs() -> None:
    route = day(
        1,
        visit(1, 1, 540, 600),
        visit(2, 2, 625, 680, (25, "driving")),
        visit(3, 4, 705, 760, (25, "driving")),
    )
    client = FakeTransit({(PLACES[1], PLACES[2]): TransitUnavailableError("HTTP 500")})
    answer = suggest([route], client)

    assert answer.available is True
    assert statuses(answer) == ["unavailable", "suggested"]


def test_any_error_of_the_client_is_unavailable() -> None:
    answer = suggest([one_leg()], FakeTransit(default=RuntimeError("bug")))

    assert statuses(answer) == ["unavailable"]


def test_a_place_without_coordinates_is_unavailable() -> None:
    route = day(1, visit(1, 1, 540, 600), visit(2, 99, 625, 680, (25, "driving")))
    client = FakeTransit()
    answer = suggest([route], client)

    assert statuses(answer) == ["unavailable"]
    assert client.calls == []


# --- available ---------------------------------------------------------------------------------


def test_without_a_key_nothing_is_available() -> None:
    answer = suggest([two_legs()], None)

    assert answer.available is False
    assert statuses(answer) == ["unavailable", "unavailable"]


def test_when_every_request_fails_nothing_is_available() -> None:
    answer = suggest([two_legs()], FakeTransit(default=TransitUnavailableError("timeout")))

    assert answer.available is False
    assert statuses(answer) == ["unavailable", "unavailable"]


def test_when_the_limit_is_reached_for_every_leg_nothing_is_available() -> None:
    answer = suggest([two_legs()], FakeTransit(default=TransitLimitError("HTTP 429")))

    assert answer.available is False
    assert statuses(answer) == ["limit_reached", "limit_reached"]


def test_a_route_without_legs_is_available_and_asks_nothing() -> None:
    # No request was needed, so nothing failed: the page shows no "not available" message.
    client = FakeTransit()
    answer = suggest([day(1, visit(1, 1, 540, 600))], client)

    assert answer.available is True
    assert answer.legs == []
    assert client.calls == []


def test_answers_from_the_cache_keep_the_route_available() -> None:
    cache = TransitCache()
    suggest([one_leg()], FakeTransit(), cache=cache)
    route = day(
        1,
        visit(1, 1, 540, 600),
        visit(2, 2, 660, 720, (12, "driving")),
        visit(3, 4, 780, 840, (25, "driving")),
    )
    answer = suggest([route], FakeTransit(default=TransitUnavailableError("timeout")), cache=cache)

    assert answer.available is True
    assert statuses(answer) == ["suggested", "unavailable"]


# --- Deadline ----------------------------------------------------------------------------------


def test_a_leg_still_waiting_at_the_deadline_is_unavailable() -> None:
    route = day(
        1,
        visit(1, 1, 540, 600),
        visit(2, 2, 625, 680, (25, "driving")),
        visit(3, 4, 705, 760, (25, "driving")),
    )
    stuck = threading.Event()
    client = FakeTransit(block={(PLACES[1], PLACES[2]): stuck})
    started = time.monotonic()
    try:
        answer = suggest([route], client, deadline_seconds=0.3)
    finally:
        stuck.set()

    assert time.monotonic() - started < 2
    assert statuses(answer) == ["unavailable", "suggested"]
    assert answer.available is True


# --- Departure time ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trip_date", "minute", "expected"),
    [
        # Within Google's window: the planned time itself (10:00 Istanbul = 07:00 UTC).
        (date(2026, 12, 26), 600, datetime(2026, 12, 26, 7, 0, tzinfo=UTC)),
        # After midnight of the trip day (minutes above 1440).
        (date(2026, 12, 26), 1500, datetime(2026, 12, 26, 22, 0, tzinfo=UTC)),
        # A past trip: the next Tuesday at the same time.
        (date(2026, 12, 1), 600, datetime(2026, 12, 15, 7, 0, tzinfo=UTC)),
        # The same weekday as today, but the time has passed: next week.
        (date(2026, 12, 7), 600, datetime(2026, 12, 21, 7, 0, tzinfo=UTC)),
        # The same weekday as today, later today: today.
        (date(2026, 12, 7), 960, datetime(2026, 12, 14, 13, 0, tzinfo=UTC)),
        # More than 100 days ahead: the next Tuesday at the same time.
        (date(2027, 6, 1), 600, datetime(2026, 12, 15, 7, 0, tzinfo=UTC)),
        # Exactly 100 days ahead is still inside the window.
        (date(2027, 3, 24), 900, datetime(2027, 3, 24, 12, 0, tzinfo=UTC)),
    ],
)
def test_departure_time(trip_date: date, minute: int, expected: datetime) -> None:
    assert departure_time(trip_date, minute, NOW)[0] == expected


def test_a_past_trip_asks_for_a_future_departure() -> None:
    client = FakeTransit()
    suggest([one_leg()], client, start_date=date(2026, 11, 1))

    [(_, _, departure)] = client.calls
    assert departure > NOW
    assert departure.weekday() == date(2026, 11, 1).weekday()


# --- Cache -------------------------------------------------------------------------------------


def test_the_same_leg_is_asked_once() -> None:
    cache = TransitCache()
    client = FakeTransit()
    first = suggest([two_legs()], client, cache=cache)
    second = suggest([two_legs()], client, cache=cache)

    assert len(client.calls) == 2  # one per leg, the first time only
    assert second == first


def test_no_transit_is_kept_too() -> None:
    cache = TransitCache()
    client = FakeTransit(default=None)
    suggest([one_leg()], client, cache=cache)
    answer = suggest([one_leg()], client, cache=cache)

    assert len(client.calls) == 1
    assert statuses(answer) == ["no_transit"]


def test_a_failure_is_not_kept() -> None:
    cache = TransitCache()
    suggest([one_leg()], FakeTransit(default=TransitUnavailableError("timeout")), cache=cache)
    working = FakeTransit()
    answer = suggest([one_leg()], working, cache=cache)

    assert len(working.calls) == 1
    assert statuses(answer) == ["suggested"]


def test_a_kept_answer_is_compared_with_each_legs_own_walk() -> None:
    # The same pair and hour: Google is asked once, and each leg compares with its own walk.
    cache = TransitCache()
    client = FakeTransit()
    driving = suggest([one_leg()], client, cache=cache)
    walking = suggest([one_leg(travel=(20, "walking"))], client, cache=cache)

    assert len(client.calls) == 1
    assert statuses(driving) == ["suggested"]
    assert statuses(walking) == ["walking_shorter"]


def test_another_hour_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    suggest([one_leg(departure=700)], client, cache=cache)  # 11:40 instead of 10:00

    assert len(client.calls) == 2


def test_another_weekday_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    suggest([one_leg()], client, cache=cache, start_date=TRIP_START + timedelta(days=1))

    assert len(client.calls) == 2


def test_a_kept_answer_expires_after_a_day() -> None:
    clock = FakeMonotonic()
    cache = TransitCache(ttl_seconds=86_400, clock=clock)
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    clock.now += 86_399
    suggest([one_leg()], client, cache=cache)
    assert len(client.calls) == 1

    clock.now += 2
    suggest([one_leg()], client, cache=cache)
    assert len(client.calls) == 2


def test_the_cache_drops_the_oldest_entries_when_full() -> None:
    cache = TransitCache(max_entries=2)
    client = FakeTransit()
    for start in (TRIP_START, TRIP_START + timedelta(days=1), TRIP_START + timedelta(days=2)):
        suggest([one_leg()], client, cache=cache, start_date=start)
    assert len(client.calls) == 3

    suggest([one_leg()], client, cache=cache, start_date=TRIP_START)
    assert len(client.calls) == 4  # the first one was dropped
    suggest([one_leg()], client, cache=cache, start_date=TRIP_START + timedelta(days=2))
    assert len(client.calls) == 4  # the last one is still there


# --- Size --------------------------------------------------------------------------------------


def test_a_long_path_is_thinned_and_keeps_both_ends() -> None:
    path = [(41.0 + i * 1e-5, 29.0 + i * 1e-5) for i in range(2000)]
    long_line = T1.model_copy(update={"path": path})
    answer = suggest(
        [one_leg()],
        FakeTransit(default=BY_TRAM.model_copy(update={"lines": [long_line]})),
    )

    suggestion = answer.legs[0].suggestion
    assert suggestion is not None
    thinned = suggestion.lines[0].path
    assert len(thinned) <= MAX_PATH_POINTS
    assert thinned[0] == path[0]
    assert thinned[-1] == path[-1]


def test_the_answer_for_a_full_route_stays_small() -> None:
    # Three days of 13 visits, every leg with two long rides: the worst case the page loads next
    # to the route.
    path = [(round(41.0 + i * 1e-5, 5), round(28.9 + i * 2e-5, 5)) for i in range(3000)]
    lines = [T1.model_copy(update={"path": path}), T1.model_copy(update={"path": path[::-1]})]
    places = {n: Coordinate(lat=41.0 + n / 1000, lon=28.9 + n / 1000) for n in range(1, 40)}
    days = []
    for number in range(1, 4):
        ids = range((number - 1) * 13 + 1, number * 13 + 1)
        stops = [
            visit(
                position,
                place_id,
                540 + 45 * (position - 1),
                560 + 45 * (position - 1),
                None if position == 1 else (25, "walking"),
            )
            for position, place_id in enumerate(ids, start=1)
        ]
        days.append(day(number, *stops))
    answer = suggest_transit(
        days,
        TRIP_START,
        places,
        client=FakeTransit(default=BY_TRAM.model_copy(update={"minutes": 10, "lines": lines})),
        cache=TransitCache(),
        now=NOW,
    )

    assert len(answer.legs) == 36
    assert all(leg.status == "suggested" for leg in answer.legs)
    size = len(json.dumps(answer.model_dump(mode="json"), separators=(",", ":")))
    assert size < 200_000


# --- Dependencies ------------------------------------------------------------------------------


def _request_with(settings: Settings) -> Any:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def test_without_a_key_there_is_no_client() -> None:
    settings = Settings(_env_file=None, google_routes_api_key=None)

    assert get_transit_client(_request_with(settings)) is None


def test_with_a_key_the_client_is_googles() -> None:
    settings = Settings(_env_file=None, google_routes_api_key="not-a-real-key")

    assert isinstance(get_transit_client(_request_with(settings)), GoogleRoutesClient)


def test_the_cache_is_shared_by_the_requests() -> None:
    assert get_transit_cache() is get_transit_cache()


def test_a_place_that_lost_its_coordinates_gets_no_kept_answer() -> None:
    # The cache is keyed by the coordinates sent to Google, so without them nothing matches.
    cache = TransitCache()
    suggest([one_leg()], FakeTransit(), cache=cache)
    client = FakeTransit()
    answer = suggest_transit([one_leg()], TRIP_START, {}, client=client, cache=cache, now=NOW)

    assert statuses(answer) == ["unavailable"]
    assert client.calls == []


def test_a_long_walk_is_thinned_too() -> None:
    walk = [(41.0 + i * 1e-5, 29.0) for i in range(1500)]
    answer = suggest([one_leg()], FakeTransit(default=BY_TRAM.model_copy(update={"walks": [walk]})))

    suggestion = answer.legs[0].suggestion
    assert suggestion is not None
    [thinned] = suggestion.walks
    assert len(thinned) <= MAX_PATH_POINTS
    assert (thinned[0], thinned[-1]) == (walk[0], walk[-1])


# --- Shared bounds on Google calls (#219 review, Celil 2) --------------------------------------


def _legs_from(first_place: int, count: int) -> RouteDay:
    """`count` driving legs through places first_place, first_place + 1, ... (all in PLACES_10)."""
    stops = [visit(1, first_place, 540, 600)]
    for n in range(1, count + 1):
        start = 600 + 60 * (n - 1)
        stops.append(visit(n + 1, first_place + n, start + 20, start + 60, (20, "driving")))
    return day(1, *stops)


PLACES_10 = {n: Coordinate(lat=41.0 + n / 100, lon=28.9 + n / 100) for n in range(1, 30)}


def test_identical_legs_asked_at_the_same_time_make_one_call() -> None:
    # Two pages open the same route at once: the second waits for the first page's call.
    release = threading.Event()
    client = FakeTransit(block={(PLACES[1], PLACES[2]): release})
    cache = TransitCache()
    answers: list[RouteTransit] = []

    def ask() -> None:
        answers.append(suggest([one_leg()], client, cache=cache))

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for thread in threads:
        thread.start()
    time.sleep(0.2)
    release.set()
    for thread in threads:
        thread.join(5)

    assert len(client.calls) == 1
    assert [statuses(answer) for answer in answers] == [["suggested"], ["suggested"]]


def test_at_most_four_google_calls_run_at_once_in_the_whole_process() -> None:
    # Three routes of four legs each, asked at the same time: one shared bound, not one per page.
    gate = threading.Event()
    client = FakeTransit()
    original = client._answer

    def slow(origin: Coordinate, destination: Coordinate) -> TransitSuggestion | None:
        gate.wait(0.3)
        return original(origin, destination)

    client._answer = slow  # type: ignore[method-assign]
    threads = [
        threading.Thread(
            target=suggest_transit,
            args=([_legs_from(first, 4)], TRIP_START, PLACES_10),
            kwargs={"client": client, "cache": TransitCache(), "now": NOW},
        )
        for first in (1, 10, 20)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    assert len(client.calls) == 12
    assert client.most_at_once <= MAX_CONCURRENT_CALLS == 4


def test_a_call_waiting_in_the_queue_at_the_deadline_never_starts() -> None:
    # One call at a time: the first one hangs past the deadline, the second one must not start.
    stuck = threading.Event()
    client = FakeTransit(block={(PLACES[1], PLACES[2]): stuck})
    calls = TransitCalls(max_concurrent=1)
    route = day(
        1,
        visit(1, 1, 540, 600),
        visit(2, 2, 625, 680, (25, "driving")),
        visit(3, 4, 705, 760, (25, "driving")),
    )
    try:
        answer = suggest([route], client, deadline_seconds=0.3, calls=calls)
    finally:
        stuck.set()
    calls.shutdown()

    assert statuses(answer) == ["unavailable", "unavailable"]
    assert [(origin, destination) for origin, destination, _ in client.calls] == [
        (PLACES[1], PLACES[2])
    ]


def test_a_call_gets_no_more_time_than_the_deadline_leaves() -> None:
    client = FakeTransit()
    suggest([one_leg()], client, deadline_seconds=1.5, calls=TransitCalls())

    [timeout] = client.timeouts
    assert 0 < timeout <= 1.5


# --- At most 100 Google requests per account and Istanbul day (#219 review, Celil 2) -------------


def test_an_account_asks_google_at_most_its_daily_number_of_legs() -> None:
    calls = TransitCalls(per_account_per_day=3)
    client = FakeTransit()
    answer = suggest_transit(
        [_legs_from(1, 5)],
        TRIP_START,
        PLACES_10,
        client=client,
        cache=TransitCache(),
        now=NOW,
        calls=calls,
        account="elena",
    )

    # Counted when a call starts, and the legs start in parallel: which three get through varies.
    assert len(client.calls) == 3
    assert sorted(statuses(answer)) == ["limit_reached"] * 2 + ["suggested"] * 3
    assert answer.available is True
    assert calls.used("elena", NOW.date()) == 3


def test_legs_from_the_cache_do_not_count_and_another_account_has_its_own_count() -> None:
    calls = TransitCalls(per_account_per_day=2)
    cache = TransitCache()
    client = FakeTransit()

    def ask(account: str, legs: int = 2) -> RouteTransit:
        return suggest_transit(
            [_legs_from(1, legs)],
            TRIP_START,
            PLACES_10,
            client=client,
            cache=cache,
            now=NOW,
            calls=calls,
            account=account,
        )

    ask("elena")
    again = ask("elena")  # both legs from the cache: nothing counted
    more = ask("elena", legs=3)  # the third leg is new, and Elena's two are used up
    other = ask("deniz", legs=3)

    assert statuses(again) == ["suggested", "suggested"]
    assert statuses(more) == ["suggested", "suggested", "limit_reached"]
    assert statuses(other) == ["suggested"] * 3
    assert len(client.calls) == 3


def test_the_daily_count_starts_again_at_midnight_istanbul_time() -> None:
    calls = TransitCalls(per_account_per_day=1)
    client = FakeTransit()
    # 20:59 UTC is 23:59 in Istanbul; 21:00 UTC is already the next day there.
    before_midnight = datetime(2026, 12, 14, 20, 59, tzinfo=UTC)

    def ask(now: datetime) -> RouteTransit:
        return suggest_transit(
            [_legs_from(1, 1)],
            TRIP_START,
            PLACES_10,
            client=client,
            cache=TransitCache(),
            now=now,
            calls=calls,
            account="elena",
        )

    assert statuses(ask(before_midnight)) == ["suggested"]
    assert statuses(ask(before_midnight)) == ["limit_reached"]
    assert statuses(ask(before_midnight + timedelta(minutes=1))) == ["suggested"]


def test_when_the_account_has_no_requests_left_nothing_is_asked() -> None:
    calls = TransitCalls(per_account_per_day=0)
    client = FakeTransit()
    answer = suggest([two_legs()], client, calls=calls, account="elena")

    assert client.calls == []
    assert statuses(answer) == ["limit_reached", "limit_reached"]
    assert answer.available is False


def test_the_daily_bound_is_100_requests() -> None:
    assert TransitCalls().per_account_per_day == 100


# --- The cache key is what Google is asked (#219 review, Celil 6) ------------------------------


def test_another_minute_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    suggest([one_leg(departure=610)], client, cache=cache)  # 10:10 instead of 10:00

    assert len(client.calls) == 2


def test_the_same_weekday_of_another_week_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    suggest([one_leg()], client, cache=cache, start_date=TRIP_START + timedelta(weeks=1))

    assert len(client.calls) == 2


def test_a_place_that_moved_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    suggest([one_leg()], client, cache=cache)
    moved = {**PLACES, 2: Coordinate(lat=41.03, lon=28.98)}
    suggest_transit([one_leg()], TRIP_START, moved, client=client, cache=cache, now=NOW)

    assert len(client.calls) == 2


def test_another_accommodation_is_asked_again() -> None:
    cache = TransitCache()
    client = FakeTransit()
    route = day(1, visit(1, 1, 565, 625, (25, "driving")))
    suggest([route], client, cache=cache, accommodation=STAY)
    suggest([route], client, cache=cache, accommodation=Coordinate(lat=41.04, lon=28.99))

    assert len(client.calls) == 2


def test_expired_answers_are_removed_not_only_skipped() -> None:
    clock = FakeMonotonic()
    cache = TransitCache(ttl_seconds=60, clock=clock)
    client = FakeTransit()
    for start in (TRIP_START, TRIP_START + timedelta(days=1)):
        suggest([one_leg()], client, cache=cache, start_date=start)
    assert len(cache) == 2

    clock.now += 61
    suggest([one_leg()], client, cache=cache, start_date=TRIP_START + timedelta(days=2))

    assert len(cache) == 1


# --- Departure (#219 review, Celil 7) ----------------------------------------------------------


def test_the_first_leg_leaves_when_the_day_starts_even_if_the_first_visit_waits() -> None:
    # The engine leaves the accommodation at 09:00, arrives at 09:25 and waits until 10:00.
    route = day(1, visit(1, 1, 600, 660, (25, "driving")))
    client = FakeTransit()
    suggest([route], client, accommodation=STAY)

    assert client.calls[0][2] == datetime(2026, 12, 26, 6, 0, tzinfo=UTC)  # 09:00 Istanbul


def test_the_day_start_comes_from_the_settings() -> None:
    route = day(1, visit(1, 1, 600, 660, (25, "driving")))
    client = FakeTransit()
    suggest([route], client, accommodation=STAY, day_start=8 * 60 + 30)

    assert client.calls[0][2] == datetime(2026, 12, 26, 5, 30, tzinfo=UTC)  # 08:30 Istanbul


def test_a_departure_in_the_next_minutes_is_moved_a_week_and_marked_estimated() -> None:
    # Google may get it after it has passed: asked one week later, at the same time.
    departure, estimated = departure_time(date(2026, 12, 14), 15 * 60 + 2, NOW)

    assert departure == datetime(2026, 12, 21, 12, 2, tzinfo=UTC)
    assert estimated is True


def test_a_departure_inside_googles_window_is_not_estimated() -> None:
    departure, estimated = departure_time(TRIP_START, 600, NOW)

    assert departure == datetime(2026, 12, 26, 7, 0, tzinfo=UTC)
    assert estimated is False


def test_a_moved_departure_never_leaves_googles_window() -> None:
    for days_ahead in range(-400, 400, 7):
        for minute in (0, 600, 1439, 1500, 2879):
            trip = NOW.date() + timedelta(days=days_ahead)
            departure, _ = departure_time(trip, minute, NOW)
            assert NOW + timedelta(minutes=5) < departure <= NOW + timedelta(days=MAX_DAYS_AHEAD)


def test_a_leg_whose_date_was_moved_is_marked_estimated() -> None:
    past = suggest([one_leg()], FakeTransit(), start_date=date(2026, 11, 1))
    coming = suggest([one_leg()], FakeTransit())

    assert [leg.estimated for leg in past.legs] == [True]
    assert [leg.estimated for leg in coming.legs] == [False]


# --- Version (#219 review, Celil 3) ------------------------------------------------------------


def test_the_answer_carries_the_version_it_was_made_for() -> None:
    assert suggest([one_leg()], FakeTransit(), version=7).version == 7


# --- Bounded work, counted when it starts, a pause after 429 (#219 re-review, Celil 1) -----------


def _blocked_client(n_legs: int) -> tuple[FakeTransit, threading.Event]:
    release = threading.Event()

    # Google is asked with the coordinates rounded to 5 decimals.
    def asked(n: int) -> Coordinate:
        return Coordinate(lat=round(PLACES_10[n].lat, 5), lon=round(PLACES_10[n].lon, 5))

    block = {(asked(n), asked(n + 1)): release for n in range(1, n_legs + 1)}
    return FakeTransit(block=block), release


def test_a_leg_never_started_is_not_counted_and_never_stays_queued() -> None:
    # Celil's probe: 12 legs, one call at a time, all stuck: only the started one is counted, and
    # the ones still queued at the deadline are cancelled, not left behind for later.
    client, release = _blocked_client(12)
    calls = TransitCalls(max_concurrent=1)
    try:
        answer = suggest_transit(
            [_legs_from(1, 12)],
            TRIP_START,
            PLACES_10,
            client=client,
            cache=TransitCache(),
            now=NOW,
            calls=calls,
            account="elena",
            deadline_seconds=0.3,
        )
        queued_after = calls.pending
    finally:
        release.set()
    calls.shutdown()

    assert statuses(answer) == ["unavailable"] * 12
    assert len(client.calls) == 1
    assert calls.used("elena", NOW.date()) == 1
    assert queued_after <= 1  # only the call already running
    assert calls.pending == 0


def test_no_more_than_the_bound_waits_and_the_rest_are_unavailable_at_once() -> None:
    client, release = _blocked_client(6)
    calls = TransitCalls(max_concurrent=1, max_pending=2)
    started = time.monotonic()
    try:
        answer = suggest_transit(
            [_legs_from(1, 6)],
            TRIP_START,
            PLACES_10,
            client=client,
            cache=TransitCache(),
            now=NOW,
            calls=calls,
            account="elena",
            deadline_seconds=0.3,
        )
    finally:
        release.set()
    calls.shutdown()

    assert statuses(answer) == ["unavailable"] * 6
    assert len(client.calls) == 1
    assert calls.used("elena", NOW.date()) == 1
    assert time.monotonic() - started < 2


def test_after_googles_429_nothing_is_asked_for_a_while() -> None:
    # One clock for the pause and the deadline: a deadline on the real clock can lie before the
    # fake one on a freshly started machine.
    clock = FakeMonotonic()
    calls = TransitCalls(cooldown_seconds=60, clock=clock)
    refused = FakeTransit(default=TransitLimitError("HTTP 429"))
    first = suggest([one_leg()], refused, calls=calls, account="elena", clock=clock)

    working = FakeTransit()
    clock.now += 59
    paused = suggest([one_leg()], working, calls=calls, account="elena", clock=clock)
    clock.now += 2
    later = suggest([one_leg()], working, calls=calls, account="elena", clock=clock)

    assert statuses(first) == ["limit_reached"]
    assert statuses(paused) == ["limit_reached"]
    assert statuses(later) == ["suggested"]
    assert len(working.calls) == 1
    # The pause costs the account nothing; the refused call did count, as it reached Google.
    assert calls.used("elena", NOW.date()) == 2


def test_a_cache_hit_found_while_the_call_ends_is_never_asked_again() -> None:
    # The call keeps its answer before it leaves the in-flight table, and both are looked up under
    # one lock, so a second request at any moment either joins the call or finds the answer.
    calls = TransitCalls()
    cache = TransitCache()
    client = FakeTransit()
    original = client._answer
    ended = threading.Event()

    def answer_then_wait(origin: Coordinate, destination: Coordinate) -> TransitSuggestion | None:
        result = original(origin, destination)
        ended.set()
        return result

    client._answer = answer_then_wait  # type: ignore[method-assign]
    answers = [suggest([one_leg()], client, cache=cache, calls=calls) for _ in range(3)]

    assert len(client.calls) == 1
    assert [statuses(answer) for answer in answers] == [["suggested"]] * 3


def test_the_request_and_the_cache_key_use_the_same_coordinates() -> None:
    # Celil: the key was rounded, the request was not, so two places 0.4 m apart shared an answer
    # asked for only one of them.
    places = {
        1: Coordinate(lat=41.008624, lon=28.978024),
        2: Coordinate(lat=41.025674, lon=28.974124),
    }
    client = FakeTransit()
    suggest_transit([one_leg()], TRIP_START, places, client=client, cache=TransitCache(), now=NOW)

    [(origin, destination, _)] = client.calls
    assert (origin, destination) == (PLACES[1], PLACES[2])


# --- Day rollover and cache retention (#219 re-review, Celil 3 and 5) ----------------------------


def test_a_request_with_yesterdays_date_never_resets_todays_count() -> None:
    calls = TransitCalls(per_account_per_day=1)
    client = FakeTransit()
    today = datetime(2026, 12, 14, 21, 0, tzinfo=UTC)  # 00:00 in Istanbul, 15 Dec
    yesterday = today - timedelta(minutes=1)

    def ask(now: datetime, first: int) -> RouteTransit:
        return suggest_transit(
            [_legs_from(first, 1)],
            TRIP_START,
            PLACES_10,
            client=client,
            cache=TransitCache(),
            now=now,
            calls=calls,
            account="elena",
        )

    assert statuses(ask(today, 1)) == ["suggested"]
    # A request that started before midnight arrives late: it must not reset 15 Dec's count.
    assert statuses(ask(yesterday, 3)) == ["limit_reached"]
    assert statuses(ask(today, 5)) == ["limit_reached"]
    assert len(client.calls) == 1


def test_expired_answers_are_purged_without_any_new_request() -> None:
    clock = FakeMonotonic()
    cache = TransitCache(ttl_seconds=60, clock=clock)
    suggest([one_leg()], FakeTransit(), cache=cache)
    assert len(cache) == 1

    clock.now += 61
    cache.purge()

    assert len(cache) == 0


def test_no_answer_outlives_a_day_with_the_sweep() -> None:
    from app.transit.service import CACHE_SWEEP_SECONDS, CACHE_TTL_SECONDS

    assert CACHE_TTL_SECONDS + CACHE_SWEEP_SECONDS <= 24 * 60 * 60


def test_the_sweep_runs_by_itself() -> None:
    clock = FakeMonotonic()
    cache = TransitCache(ttl_seconds=1, clock=clock)
    cache.put(("x",) * 4 + ("t",), None)  # type: ignore[arg-type]
    clock.now += 2
    cache.sweep_every(0.05)
    deadline = time.monotonic() + 2
    while len(cache) and time.monotonic() < deadline:
        time.sleep(0.02)

    assert len(cache) == 0


def test_cached_only_answers_from_the_cache_and_never_asks_google() -> None:
    """CR-16 edits hold the route's row lock: Stage 2 then uses the cache alone (NFR-04)."""
    cache = TransitCache()
    warm = FakeTransit()
    suggest([two_legs()], warm, cache=cache)
    assert len(warm.calls) == 2

    cold = FakeTransit()
    warmed = suggest([two_legs()], cold, cache=cache, cached_only=True)
    empty = suggest([two_legs()], cold, cache=TransitCache(), cached_only=True)

    assert cold.calls == []
    assert [leg.status for leg in warmed.legs] == [
        leg.status for leg in suggest([two_legs()], warm, cache=cache).legs
    ]
    assert all(leg.status == "unavailable" for leg in empty.legs)
