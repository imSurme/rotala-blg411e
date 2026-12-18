"""Transit suggestions for the legs of a stored route (FR-69, R17 #177; NFR-04).

Information only: the route keeps its order, times, travel legs and costs (ORS, BR-11). Every
leg between two visits of a day, and the leg from the accommodation to a day's first visit, is
asked about (the accommodation may go to Google: PO decision, 18 Dec), all legs of the route
together, in parallel under one deadline. A leg without a suggestion says why, as a short notice
on the page: Google did not answer (`unavailable`), found no connection (`no_transit`), its
answer has no ride or on a walking leg is not shorter than the planned walk (`walking_shorter`),
or Google's limit is reached (`limit_reached`). The request itself never fails because of Google.

`available` is false only without a key, or when requests were sent and none got an answer.
"""

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from fastapi import Request

from app.core.clock import ISTANBUL
from app.route_engine.distance import Coordinate
from app.schemas.route import RouteDay
from app.schemas.transit import (
    LegStatus,
    Point,
    RouteTransit,
    TransitLeg,
    TransitSuggestion,
)
from app.transit.client import GoogleRoutesClient, TransitClient, TransitLimitError

logger = logging.getLogger(__name__)

DEADLINE_SECONDS = 8.0
MAX_WORKERS = 6
# Google takes a departure time up to 100 days ahead.
MAX_DAYS_AHEAD = 100
# Points kept per ride on the map: enough for a city map, small enough for a full route.
MAX_PATH_POINTS = 100
CACHE_TTL_SECONDS = 24 * 60 * 60
CACHE_MAX_ENTRIES = 5000

# (from place, to place, weekday, hour of the departure)
# (from, to, weekday, hour); `from` is a place id, or the accommodation's rounded position.
CacheKey = tuple[int | str, int, int, int]


class TransitCache:
    """Answers per place pair, weekday and hour for a day, so reopening a route asks Google
    nothing again. Failures are never kept. Shared by the requests of one process."""

    def __init__(
        self,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        max_entries: int = CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._clock = clock
        self._entries: OrderedDict[CacheKey, tuple[float, TransitSuggestion | None]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: CacheKey) -> tuple[bool, TransitSuggestion | None]:
        """(found, answer); an answer of None means Google found no transit route."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False, None
            expires, answer = entry
            if self._clock() >= expires:
                del self._entries[key]
                return False, None
            return True, answer

    def put(self, key: CacheKey, answer: TransitSuggestion | None) -> None:
        with self._lock:
            self._entries.pop(key, None)
            self._entries[key] = (self._clock() + self._ttl, answer)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)


_CACHE = TransitCache()


def get_transit_cache() -> TransitCache:
    """The process's cache; tests replace it with a new one."""
    return _CACHE


def get_transit_client(request: Request) -> TransitClient | None:
    """The Google Routes client, or None without `GOOGLE_ROUTES_API_KEY` (the feature is off).

    Tests replace it with a fake, so they never call Google.
    """
    key = request.app.state.settings.google_routes_api_key
    return None if key is None else GoogleRoutesClient(key.get_secret_value())


def departure_time(trip_date: date, minute: int, now: datetime) -> datetime:
    """When the leg starts, in UTC; a time Google cannot take moves to the same weekday and time
    in the coming week (a past trip, or one more than 100 days ahead)."""
    planned = datetime.combine(trip_date, datetime.min.time(), ISTANBUL) + timedelta(minutes=minute)
    if now < planned <= now + timedelta(days=MAX_DAYS_AHEAD):
        return planned.astimezone(UTC)
    weeks = (now - planned) // timedelta(weeks=1) + 1
    moved = planned + timedelta(weeks=weeks)
    return moved.astimezone(UTC)


def _thin(path: list[Point]) -> list[Point]:
    """At most MAX_PATH_POINTS points, evenly spread, both ends kept."""
    if len(path) <= MAX_PATH_POINTS:
        return path
    step = (len(path) - 1) / (MAX_PATH_POINTS - 1)
    return [path[round(i * step)] for i in range(MAX_PATH_POINTS)]


def _thinned(answer: TransitSuggestion | None) -> TransitSuggestion | None:
    if answer is None:
        return None
    lines = [line.model_copy(update={"path": _thin(line.path)}) for line in answer.lines]
    walks = [_thin(walk) for walk in answer.walks]
    return answer.model_copy(update={"lines": lines, "walks": walks})


def _status(
    answer: TransitSuggestion | None, walking_minutes: int | None
) -> tuple[LegStatus, TransitSuggestion | None]:
    """A suggestion when it has a ride and, on a walking leg, is shorter than the planned walk.

    A driving leg has no walk to compare with: the engine drives because walking is too long, so
    transit is the traveler's choice without a car.
    """
    if answer is None:
        return "no_transit", None
    if not answer.lines or (walking_minutes is not None and answer.minutes >= walking_minutes):
        return "walking_shorter", None
    return "suggested", answer


@dataclass(frozen=True)
class _Leg:
    day_number: int
    # None: the leg starts at the accommodation, `start`.
    from_id: int | None
    start: Coordinate | None
    to_id: int
    to_position: int
    departure: datetime
    key: CacheKey
    # The planned walk of a walking leg; None for a driving leg.
    planned_walk: int | None

    def origin(self, places: Mapping[int, Coordinate]) -> Coordinate | None:
        return self.start if self.from_id is None else places.get(self.from_id)


def _legs(
    days: Sequence[RouteDay], start_date: date, now: datetime, accommodation: Coordinate | None
) -> list[_Leg]:
    """Every leg of each day to a visit, from the last visit or the accommodation, with its
    departure and cache key."""
    stay = None if accommodation is None else f"{accommodation.lat:.5f},{accommodation.lon:.5f}"
    legs: list[_Leg] = []
    for day in days:
        trip_date = start_date + timedelta(days=day.day_number - 1)
        last_visit: int | None = None
        for previous, stop in zip([None, *day.stops], day.stops, strict=False):
            if stop.kind != "visit" or stop.place_id is None:
                continue
            travel = stop.travel_minutes_from_previous
            origin: int | str | None = last_visit if last_visit is not None else stay
            if origin is not None and travel is not None and stop.travel_mode is not None:
                # The leg starts when the stop before it ends (a meal or the last visit); the
                # first leg of a day when its travel before the visit starts.
                start = previous.departure_minute if previous else stop.arrival_minute - travel
                departure = departure_time(trip_date, start, now)
                local = departure.astimezone(ISTANBUL)
                legs.append(
                    _Leg(
                        day_number=day.day_number,
                        from_id=last_visit,
                        start=accommodation if last_visit is None else None,
                        to_id=stop.place_id,
                        to_position=stop.position,
                        departure=departure,
                        key=(origin, stop.place_id, local.weekday(), local.hour),
                        planned_walk=travel if stop.travel_mode == "walking" else None,
                    )
                )
            last_visit = stop.place_id
    return legs


def _ask(
    client: TransitClient,
    to_ask: Mapping[CacheKey, _Leg],
    places: Mapping[int, Coordinate],
    cache: TransitCache,
    answers: dict[CacheKey, TransitSuggestion | None],
    deadline_seconds: float,
) -> set[CacheKey]:
    """Ask Google for each leg in parallel until the deadline; returns the keys refused by
    Google's limit. Answers go to `answers` and the cache; failures to neither."""
    executor = ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(to_ask)))
    try:
        futures: dict[CacheKey, Future[TransitSuggestion | None]] = {
            key: executor.submit(
                client.transit, leg.origin(places), places[leg.to_id], leg.departure
            )
            for key, leg in to_ask.items()
        }
        wait(futures.values(), timeout=deadline_seconds)
    finally:
        # A request still running ends at its own timeout; nobody waits for it.
        executor.shutdown(wait=False, cancel_futures=True)
    limited: set[CacheKey] = set()
    for key, future in futures.items():
        if not future.done() or future.cancelled():
            logger.warning("transit request still waiting at the deadline")
            continue
        error = future.exception()
        if isinstance(error, TransitLimitError):
            logger.warning("transit request refused: Google's limit is reached")
            limited.add(key)
            continue
        if error is not None:
            # The exception's class only: a message could carry parts of the answer.
            logger.warning("transit request failed: %s", type(error).__name__)
            continue
        answer = _thinned(future.result())
        cache.put(key, answer)
        answers[key] = answer
    return limited


def suggest_transit(
    days: Sequence[RouteDay],
    start_date: date,
    places: Mapping[int, Coordinate],
    *,
    client: TransitClient | None,
    cache: TransitCache,
    now: datetime,
    deadline_seconds: float = DEADLINE_SECONDS,
    accommodation: Coordinate | None = None,
) -> RouteTransit:
    """A transit suggestion, or the reason there is none, for every leg between two visits and,
    with an accommodation, for each day's first leg from it.

    Implements FR-69 (R17, #177) and NFR-04; information only, the route does not change.
    """
    legs = _legs(days, start_date, now, accommodation)
    answers: dict[CacheKey, TransitSuggestion | None] = {}
    to_ask: dict[CacheKey, _Leg] = {}
    limited: set[CacheKey] = set()
    for leg in legs if client is not None else []:
        hit, answer = cache.get(leg.key)
        if hit:
            answers[leg.key] = answer
        elif leg.origin(places) is not None and leg.to_id in places:
            to_ask[leg.key] = leg
    if client is not None and to_ask:
        limited = _ask(client, to_ask, places, cache, answers, deadline_seconds)
    available = client is not None and (not to_ask or bool(answers))
    result: list[TransitLeg] = []
    for leg in legs:
        status: LegStatus
        suggestion: TransitSuggestion | None = None
        if leg.key in answers:
            status, suggestion = _status(answers[leg.key], leg.planned_walk)
        elif leg.key in limited:
            status = "limit_reached"
        else:
            status = "unavailable"
        result.append(
            TransitLeg(
                day_number=leg.day_number,
                from_place_id=leg.from_id,
                to_place_id=leg.to_id,
                to_position=leg.to_position,
                status=status,
                suggestion=suggestion,
            )
        )
    return RouteTransit(available=available, legs=result)
