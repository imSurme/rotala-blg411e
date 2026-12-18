"""Transit suggestions for the legs of a stored route (FR-69, R17 #177; NFR-04).

Information only: the route keeps its order, times, travel legs and costs (ORS, BR-11). Every
leg between two visits of a day, and the leg from the accommodation to a day's first visit, is
asked about (the accommodation may go to Google: PO decision, 18 Dec), all legs of the route
together, in parallel under one deadline. A leg without a suggestion says why, as a short notice
on the page: Google did not answer (`unavailable`), found no connection (`no_transit`), its
answer has no ride or on a walking leg is not shorter than the planned walk (`walking_shorter`),
or Google's limit or the account's daily number of requests is reached (`limit_reached`). The
request itself never fails because of Google.

Google is asked through one process-wide `TransitCalls` (#219 review): at most
`MAX_CONCURRENT_CALLS` calls at once, one call for identical legs asked at the same time, no call
started after its request's deadline and none given more time than the deadline leaves, and at
most `PER_ACCOUNT_PER_DAY` calls per account and Istanbul day (legs answered from the cache are not
counted). The project's Routes quota is 500 requests a day and a 3-day route has about 15 to 20
legs, so no account can use up the day's quota. The count is kept in memory: the API runs as one
process (Render), and a restart starts it again.

`available` is false only without a key, or when requests were needed and none got an answer.
"""

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial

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
from app.transit.client import (
    TIMEOUT_SECONDS,
    GoogleRoutesClient,
    TransitClient,
    TransitLimitError,
    TransitUnavailableError,
)

logger = logging.getLogger(__name__)

DEADLINE_SECONDS = 8.0
MAX_CONCURRENT_CALLS = 4
PER_ACCOUNT_PER_DAY = 100
# Google takes a departure time up to 100 days ahead; one in the next minutes may have passed
# when Google reads it, so it moves on a week like a past one.
MAX_DAYS_AHEAD = 100
DEPARTURE_MARGIN = timedelta(minutes=5)
# The engine's day starts at 09:00 (BR-11, `day_window_start`).
DAY_START_MINUTE = 9 * 60
# Points kept per ride on the map: enough for a city map, small enough for a full route.
MAX_PATH_POINTS = 100
CACHE_TTL_SECONDS = 24 * 60 * 60
CACHE_MAX_ENTRIES = 5000

# Exactly what Google is asked: origin lat, lon, destination lat, lon (5 decimals, about 1 m) and
# the departure in UTC to the minute.
CacheKey = tuple[float, float, float, float, str]


def _key(origin: Coordinate, destination: Coordinate, departure: datetime) -> CacheKey:
    return (
        round(origin.lat, 5),
        round(origin.lon, 5),
        round(destination.lat, 5),
        round(destination.lon, 5),
        departure.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ"),
    )


class TransitCache:
    """Google's answers per request (both ends and the departure) for a day, so reopening a route
    asks Google nothing again. Failures are never kept; expired answers are removed. Shared by the
    requests of one process."""

    def __init__(
        self,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        max_entries: int = CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._clock = clock
        # Oldest first: every entry lives as long, so the expired ones are at the front.
        self._entries: OrderedDict[CacheKey, tuple[float, TransitSuggestion | None]] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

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
            now = self._clock()
            while self._entries and next(iter(self._entries.values()))[0] <= now:
                self._entries.popitem(last=False)
            self._entries.pop(key, None)
            self._entries[key] = (now + self._ttl, answer)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)


class TransitCalls:
    """The process's calls to Google: one bounded pool, one call per identical request in flight,
    and a daily number of calls per account (Istanbul day). Shared by the requests of one process.
    """

    def __init__(
        self,
        max_concurrent: int = MAX_CONCURRENT_CALLS,
        per_account_per_day: int = PER_ACCOUNT_PER_DAY,
    ) -> None:
        self.per_account_per_day = per_account_per_day
        self._executor = ThreadPoolExecutor(max_concurrent, thread_name_prefix="transit")
        self._lock = threading.Lock()
        self._in_flight: dict[CacheKey, Future[TransitSuggestion | None]] = {}
        self._day: date | None = None
        self._used: dict[Hashable, int] = {}

    def ask(
        self,
        key: CacheKey,
        call: Callable[[], TransitSuggestion | None],
        *,
        account: Hashable | None,
        today: date,
    ) -> Future[TransitSuggestion | None] | None:
        """The call already running for `key`, or a new one; None when `account` has no calls
        left today (joining a running call costs nothing). Without an account (scripts), no
        count."""
        with self._lock:
            running = self._in_flight.get(key)
            if running is not None:
                return running
            if account is not None and not self._take(account, today):
                return None
            future = self._executor.submit(call)
            self._in_flight[key] = future
        future.add_done_callback(partial(self._finished, key))
        return future

    def _take(self, account: Hashable, today: date) -> bool:
        if self._day != today:
            self._day, self._used = today, {}
        used = self._used.get(account, 0)
        if used >= self.per_account_per_day:
            return False
        self._used[account] = used + 1
        return True

    def _finished(self, key: CacheKey, future: Future[TransitSuggestion | None]) -> None:
        with self._lock:
            if self._in_flight.get(key) is future:
                del self._in_flight[key]

    def shutdown(self) -> None:
        """Waits for the calls still running; for tests."""
        self._executor.shutdown(wait=True)


_CACHE = TransitCache()
_CALLS = TransitCalls()


def get_transit_cache() -> TransitCache:
    """The process's cache; tests replace it with a new one."""
    return _CACHE


def get_transit_calls() -> TransitCalls:
    """The process's calls to Google; tests replace them with new ones."""
    return _CALLS


def get_transit_client(request: Request) -> TransitClient | None:
    """The Google Routes client, or None without `GOOGLE_ROUTES_API_KEY` (the feature is off).

    Tests replace it with a fake, so they never call Google.
    """
    key = request.app.state.settings.google_routes_api_key
    return None if key is None else GoogleRoutesClient(key.get_secret_value())


def departure_time(trip_date: date, minute: int, now: datetime) -> tuple[datetime, bool]:
    """When the leg starts, in UTC, and whether that is another date than the trip's.

    A time Google cannot take (past, in the next few minutes, or more than 100 days ahead) moves
    by whole weeks to the same weekday and time in the coming week, and is marked estimated.
    """
    planned = datetime.combine(trip_date, datetime.min.time(), ISTANBUL) + timedelta(minutes=minute)
    earliest = now + DEPARTURE_MARGIN
    if earliest < planned <= now + timedelta(days=MAX_DAYS_AHEAD):
        return planned.astimezone(UTC), False
    weeks = (earliest - planned) // timedelta(weeks=1) + 1
    return (planned + timedelta(weeks=weeks)).astimezone(UTC), True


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
    # None: the leg starts at the accommodation.
    from_id: int | None
    to_id: int
    to_position: int
    departure: datetime
    # The departure is on another date than the trip's (`departure_time`).
    estimated: bool
    # Both ends' coordinates; None when a place has none (the leg is not asked about).
    ends: tuple[Coordinate, Coordinate] | None
    # The planned walk of a walking leg; None for a driving leg.
    planned_walk: int | None

    @property
    def key(self) -> CacheKey | None:
        return None if self.ends is None else _key(*self.ends, self.departure)


def _legs(
    days: Sequence[RouteDay],
    start_date: date,
    now: datetime,
    places: Mapping[int, Coordinate],
    accommodation: Coordinate | None,
    day_start: int,
) -> list[_Leg]:
    """Every leg of each day to a visit, from the last visit or the accommodation, with its
    departure: when the stop before it ends, or for a day's first leg when the day starts (the
    engine leaves then and waits at the place if it is not open yet, FR-30)."""
    legs: list[_Leg] = []
    for day in days:
        trip_date = start_date + timedelta(days=day.day_number - 1)
        last_visit: int | None = None
        for previous, stop in zip([None, *day.stops], day.stops, strict=False):
            if stop.kind != "visit" or stop.place_id is None:
                continue
            travel = stop.travel_minutes_from_previous
            has_origin = last_visit is not None or accommodation is not None
            if has_origin and travel is not None and stop.travel_mode is not None:
                start = previous.departure_minute if previous else day_start
                departure, estimated = departure_time(trip_date, start, now)
                origin = accommodation if last_visit is None else places.get(last_visit)
                destination = places.get(stop.place_id)
                legs.append(
                    _Leg(
                        day_number=day.day_number,
                        from_id=last_visit,
                        to_id=stop.place_id,
                        to_position=stop.position,
                        departure=departure,
                        estimated=estimated,
                        ends=None
                        if origin is None or destination is None
                        else (origin, destination),
                        planned_walk=travel if stop.travel_mode == "walking" else None,
                    )
                )
            last_visit = stop.place_id
    return legs


def _call(
    client: TransitClient,
    leg: _Leg,
    cache: TransitCache,
    deadline: float,
    clock: Callable[[], float],
) -> TransitSuggestion | None:
    """One Google call in the pool: never started after the deadline, never longer than it."""
    left = deadline - clock()
    if left <= 0 or leg.ends is None or leg.key is None:
        raise TransitUnavailableError("deadline passed before the call started")
    answer = _thinned(client.transit(*leg.ends, leg.departure, timeout=min(TIMEOUT_SECONDS, left)))
    cache.put(leg.key, answer)
    return answer


def suggest_transit(
    days: Sequence[RouteDay],
    start_date: date,
    places: Mapping[int, Coordinate],
    *,
    client: TransitClient | None,
    cache: TransitCache,
    now: datetime,
    version: int = 1,
    deadline_seconds: float = DEADLINE_SECONDS,
    accommodation: Coordinate | None = None,
    calls: TransitCalls | None = None,
    account: Hashable | None = None,
    day_start: int = DAY_START_MINUTE,
    clock: Callable[[], float] = time.monotonic,
) -> RouteTransit:
    """A transit suggestion, or the reason there is none, for every leg between two visits and,
    with an accommodation, for each day's first leg from it, for the route's `version`.

    Implements FR-69 (R17, #177) and NFR-04; information only, the route does not change.
    """
    calls = calls if calls is not None else get_transit_calls()
    deadline = clock() + deadline_seconds
    today = now.astimezone(ISTANBUL).date()
    legs = _legs(days, start_date, now, places, accommodation, day_start)
    answers: dict[CacheKey, TransitSuggestion | None] = {}
    pending: dict[CacheKey, Future[TransitSuggestion | None]] = {}
    limited: set[CacheKey] = set()
    for leg in legs if client is not None else []:
        key = leg.key
        if key is None or key in answers or key in pending or key in limited:
            continue
        hit, answer = cache.get(key)
        if hit:
            answers[key] = answer
            continue
        future = calls.ask(
            key, partial(_call, client, leg, cache, deadline, clock), account=account, today=today
        )
        if future is None:
            limited.add(key)
        else:
            pending[key] = future
    if pending:
        wait(pending.values(), timeout=max(0.0, deadline - clock()))
    for key, future in pending.items():
        if not future.done():
            logger.warning("transit request still waiting at the deadline")
            continue
        error = future.exception()
        if isinstance(error, TransitLimitError):
            logger.warning("transit request refused: Google's limit is reached")
            limited.add(key)
        elif error is not None:
            # The exception's class only: a message could carry parts of the answer.
            logger.warning("transit request failed: %s", type(error).__name__)
        else:
            answers[key] = future.result()
    needed = bool(pending or limited)
    available = client is not None and (not needed or bool(answers))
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
                estimated=leg.estimated,
            )
        )
    return RouteTransit(version=version, available=available, legs=result)
