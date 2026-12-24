"""Transit suggestions for the legs of a stored route (FR-69, R17 #177; NFR-04).

Information only: the route keeps its order, times, travel legs and costs (ORS, BR-11). Every
leg between two visits of a day, and the leg from the accommodation to a day's first visit, is
asked about (the accommodation may go to Google: PO decision, 18 Dec), all legs of the route
together, in parallel under one deadline. A leg without a suggestion says why, as a short notice
on the page: Google did not answer (`unavailable`), found no connection (`no_transit`), its
answer has no ride or on a walking leg is not shorter than the planned walk (`walking_shorter`),
or Google's limit or the account's daily number of requests is reached (`limit_reached`). The
request itself never fails because of Google.

Google is asked through one process-wide `TransitCalls` (#219 reviews): at most
`MAX_CONCURRENT_CALLS` calls at once and at most `MAX_PENDING_CALLS` waiting or running (more legs
are `unavailable` at once, nothing queues without bound); the cache and the calls in flight are
looked up under one lock, so identical legs make one call; a call waiting at its request's
deadline is cancelled and never starts, and none gets more time than the deadline leaves; at most
`PER_ACCOUNT_PER_DAY` calls per account and Istanbul day, counted when a call starts (legs answered
from the cache, joined to a running call or never started are not counted); and after Google
answers 429, no call for `COOLDOWN_SECONDS`. The project's Routes quota is 500 requests a day and
a 3-day route has about 15 to 20 legs, so no account can use up the day's quota. The counts are
kept in memory: the API runs as one process (Render), and a restart starts them again.

`available` is false only without a key, or when requests were needed and none got an answer.
"""

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any

from fastapi import Request
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.clock import ISTANBUL
from app.core.config import Settings
from app.models import Place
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
# Waiting or running in the whole process: the legs of one full route (7 days of 13 visits, 91
# legs) fit; a call still waiting at its request's deadline is cancelled, so none is left behind.
MAX_PENDING_CALLS = 96
PER_ACCOUNT_PER_DAY = 100
# After Google's 429, no call for a minute (its per-minute limit).
COOLDOWN_SECONDS = 60.0
# Google takes a departure time up to 100 days ahead; one in the next minutes may have passed
# when Google reads it, so it moves on a week like a past one.
MAX_DAYS_AHEAD = 100
DEPARTURE_MARGIN = timedelta(minutes=5)
# The engine's day starts at 09:00 (BR-11, `day_window_start`).
DAY_START_MINUTE = 9 * 60
# Points kept per ride on the map: enough for a city map, small enough for a full route.
MAX_PATH_POINTS = 100
# The privacy notice says "up to a day": an answer lives 23 h 50 min, and a sweep every 10 minutes
# removes expired answers even when no request comes (#219 re-review, Celil 5).
CACHE_SWEEP_SECONDS = 10 * 60
CACHE_TTL_SECONDS = 24 * 60 * 60 - CACHE_SWEEP_SECONDS
CACHE_MAX_ENTRIES = 5000

# Exactly what Google is asked: origin lat, lon, destination lat, lon (5 decimals, about 1 m, the
# same coordinates the request carries, `_rounded`), the departure in UTC to the minute, and
# optionally any sorted `allowed_modes` filter (CR-16).
CacheKey = (
    tuple[float, float, float, float, str] | tuple[float, float, float, float, str, tuple[str, ...]]
)


def _rounded(point: Coordinate) -> Coordinate:
    return Coordinate(lat=round(point.lat, 5), lon=round(point.lon, 5))


def _key(
    origin: Coordinate,
    destination: Coordinate,
    departure: datetime,
    allowed_modes: tuple[str, ...] = (),
) -> CacheKey:
    base = (
        origin.lat,
        origin.lon,
        destination.lat,
        destination.lon,
        departure.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ"),
    )
    return (*base, allowed_modes) if allowed_modes else base


class TransitBusyError(TransitUnavailableError):
    """The process already has `MAX_PENDING_CALLS` calls waiting or running."""


class AccountLimitError(TransitLimitError):
    """The account has used its calls for the day, or Google's limit was hit a moment ago."""


class TransitCache[K: Hashable = CacheKey, V = TransitSuggestion | None]:
    """Google's answers per request (both ends and the departure) for a day, so reopening a route
    asks Google nothing again. Failures are never kept; expired answers are removed. Shared by the
    requests of one process. The paths of walks and drives use it too, with their own keys (CR-20).
    """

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
        self._entries: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def get(self, key: K) -> tuple[bool, V | None]:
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

    def purge(self) -> None:
        """Removes every expired answer."""
        with self._lock:
            self._purge(self._clock())

    def _purge(self, now: float) -> None:
        while self._entries and next(iter(self._entries.values()))[0] <= now:
            self._entries.popitem(last=False)

    def sweep_every(
        self, seconds: float = CACHE_SWEEP_SECONDS, name: str = "transit-cache-sweep"
    ) -> threading.Thread:
        """Purges in a daemon thread every `seconds`, independent of requests; for the process's
        cache."""

        def run() -> None:
            while not threading.Event().wait(seconds):
                self.purge()

        thread = threading.Thread(target=run, name=name, daemon=True)
        thread.start()
        return thread

    def put(self, key: K, answer: V) -> None:
        with self._lock:
            now = self._clock()
            self._purge(now)
            self._entries.pop(key, None)
            self._entries[key] = (now + self._ttl, answer)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)


Answer = TransitSuggestion | None


def _settled(answer: Answer = None, error: Exception | None = None) -> "Future[Answer]":
    future: Future[Answer] = Future()
    if error is None:
        future.set_result(answer)
    else:
        future.set_exception(error)
    return future


class TransitCalls:
    """The process's calls to Google: one bounded pool and queue, one call per identical request
    (the cache and the calls in flight looked up together), a daily number of calls per account
    (Istanbul day) taken when a call starts, and a pause after Google's 429. Shared by the
    requests of one process.
    """

    def __init__(
        self,
        max_concurrent: int = MAX_CONCURRENT_CALLS,
        per_account_per_day: int = PER_ACCOUNT_PER_DAY,
        *,
        max_pending: int = MAX_PENDING_CALLS,
        cooldown_seconds: float = COOLDOWN_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.per_account_per_day = per_account_per_day
        self.max_pending = max_pending
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._executor = ThreadPoolExecutor(max_concurrent, thread_name_prefix="transit")
        self._lock = threading.Lock()
        self._in_flight: dict[CacheKey, Future[Answer]] = {}
        self._day: date | None = None
        self._used: dict[Hashable, int] = {}
        self._paused_until = float("-inf")

    @property
    def pending(self) -> int:
        """Calls waiting or running."""
        with self._lock:
            return len(self._in_flight)

    def used(self, account: Hashable, today: date) -> int:
        with self._lock:
            return self._used.get(account, 0) if self._day == today else 0

    def ask(
        self,
        key: CacheKey,
        call: Callable[[], Answer],
        *,
        cache: TransitCache,
        account: Hashable | None,
        today: date,
        deadline: float,
    ) -> tuple[bool, "Future[Answer]"]:
        """(from the cache, the answer to come). The cache and the call already running for `key`
        are looked up under one lock with the registration of a new call, so two requests never
        both call Google for one key. A refused leg gets a settled future: `AccountLimitError`
        (the account's day is used up, or Google's 429 a moment ago) or `TransitBusyError` (too
        many calls waiting). Without an account (scripts), no count."""
        with self._lock:
            hit, answer = cache.get(key)
            if hit:
                return True, _settled(answer)
            running = self._in_flight.get(key)
            if running is not None:
                return False, running
            if self._clock() < self._paused_until:
                return False, _settled(error=AccountLimitError("Google's limit, pausing"))
            if account is not None and self._count(account, today) >= self.per_account_per_day:
                return False, _settled(error=AccountLimitError("the account's day is used up"))
            if len(self._in_flight) >= self.max_pending:
                return False, _settled(error=TransitBusyError("too many calls waiting"))
            future = self._executor.submit(self._start, call, account, today, deadline)
            self._in_flight[key] = future
        future.add_done_callback(partial(self._finished, key))
        return False, future

    def _count(self, account: Hashable, today: date) -> int:
        # The day only moves forward: a request still carrying yesterday's date counts against
        # today's numbers and never resets them (#219 re-review, Celil 3).
        if self._day is None or today > self._day:
            self._day, self._used = today, {}
        return self._used.get(account, 0)

    def _start(
        self, call: Callable[[], Answer], account: Hashable | None, today: date, deadline: float
    ) -> Answer:
        """Runs in the pool: counts the call only now that it really starts."""
        if self._clock() >= deadline:
            raise TransitUnavailableError("deadline passed before the call started")
        with self._lock:
            if self._clock() < self._paused_until:
                raise AccountLimitError("Google's limit, pausing")
            if account is not None:
                used = self._count(account, today)
                if used >= self.per_account_per_day:
                    raise AccountLimitError("the account's day is used up")
                self._used[account] = used + 1
        try:
            return call()
        except TransitLimitError:
            with self._lock:
                self._paused_until = self._clock() + self._cooldown
            raise

    def _finished(self, key: CacheKey, future: Future[Answer]) -> None:
        with self._lock:
            if self._in_flight.get(key) is future:
                del self._in_flight[key]

    def shutdown(self) -> None:
        """Waits for the calls still running; for tests."""
        self._executor.shutdown(wait=True)


_CACHE = TransitCache()
_CACHE.sweep_every()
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
    # None: the leg ends at the accommodation (CR-16).
    to_id: int | None
    to_position: int
    departure: datetime
    # The departure is on another date than the trip's (`departure_time`).
    estimated: bool
    # Both ends' coordinates; None when a place has none (the leg is not asked about).
    ends: tuple[Coordinate, Coordinate] | None
    # The planned walk of a walking leg; None for a driving leg.
    planned_walk: int | None
    allowed_modes: tuple[str, ...] = ()

    @property
    def key(self) -> CacheKey | None:
        return None if self.ends is None else _key(*self.ends, self.departure, self.allowed_modes)


def _legs(
    days: Sequence[RouteDay],
    start_date: date,
    now: datetime,
    places: Mapping[int, Coordinate],
    accommodation: Coordinate | None,
    day_start: int,
    allowed_modes: tuple[str, ...] = (),
) -> list[_Leg]:
    """Every leg of each day to a visit, from the last visit or the accommodation, with its
    departure: when the stop before it ends, or for a day's first leg when the day starts (the
    engine leaves then and waits at the place if it is not open yet, FR-30)."""
    legs: list[_Leg] = []
    for day in days:
        trip_date = start_date + timedelta(days=day.day_number - 1)
        last_visit: int | None = None
        for previous, stop in zip([None, *day.stops], day.stops, strict=False):
            if stop.kind == "meal":
                continue
            travel = stop.travel_minutes_from_previous
            if stop.kind == "accommodation":
                if (
                    last_visit is not None
                    and accommodation is not None
                    and travel is not None
                    and stop.travel_mode is not None
                ):
                    start = previous.departure_minute if previous else day_start
                    departure, estimated = departure_time(trip_date, start, now)
                    origin = places.get(last_visit)
                    legs.append(
                        _Leg(
                            day_number=day.day_number,
                            from_id=last_visit,
                            to_id=None,
                            to_position=stop.position,
                            departure=departure,
                            estimated=estimated,
                            ends=None
                            if origin is None
                            else (_rounded(origin), _rounded(accommodation)),
                            planned_walk=travel if stop.travel_mode == "walking" else None,
                            allowed_modes=allowed_modes,
                        )
                    )
                last_visit = None  # any next visit after a midday break departs from accommodation
                continue
            if stop.kind != "visit" or stop.place_id is None:
                continue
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
                        else (_rounded(origin), _rounded(destination)),
                        planned_walk=travel if stop.travel_mode == "walking" else None,
                        allowed_modes=allowed_modes,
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
    """One Google call in the pool: never started after the deadline, never longer than it. The
    answer is kept before the call ends, so a request that finds no call in flight finds it in
    the cache."""
    left = deadline - clock()
    if left <= 0 or leg.ends is None or leg.key is None:
        raise TransitUnavailableError("deadline passed before the call started")
    kwargs: dict[str, Any] = {"timeout": min(TIMEOUT_SECONDS, left)}
    if leg.allowed_modes:
        kwargs["allowed_modes"] = leg.allowed_modes
    answer = _thinned(client.transit(*leg.ends, leg.departure, **kwargs))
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
    allowed_modes: Sequence[str] = (),
    clock: Callable[[], float] = time.monotonic,
    cached_only: bool = False,
) -> RouteTransit:
    """A transit suggestion, or the reason there is none, for every leg between two visits and,
    with an accommodation, for each day's first leg from it, for the route's `version`.

    `cached_only`: answer from the cache alone and never ask Google, for callers that hold a
    route's row lock (CR-16 edits).

    Implements FR-69 (R17, #177) and NFR-04; information only, the route does not change.
    """
    calls = calls if calls is not None else get_transit_calls()
    deadline = clock() + deadline_seconds
    today = now.astimezone(ISTANBUL).date()
    modes = tuple(sorted(set(allowed_modes)))
    legs = _legs(days, start_date, now, places, accommodation, day_start, modes)
    answers: dict[CacheKey, TransitSuggestion | None] = {}
    pending: dict[CacheKey, Future[TransitSuggestion | None]] = {}
    limited: set[CacheKey] = set()
    for leg in legs if client is not None else []:
        key = leg.key
        if key is None or key in answers or key in pending:
            continue
        if cached_only:
            found, cached = cache.get(key)
            if found:
                answers[key] = cached
            continue
        hit, future = calls.ask(
            key,
            partial(_call, client, leg, cache, deadline, clock),
            cache=cache,
            account=account,
            today=today,
            deadline=deadline,
        )
        if hit:
            answers[key] = future.result()
        else:
            pending[key] = future
    if pending:
        wait(pending.values(), timeout=max(0.0, deadline - clock()))
    for key, future in pending.items():
        # A call still waiting in the queue never starts; one already running ends by itself
        # within its own timeout (the transport's deadline).
        if not future.done() and not future.cancel():
            logger.warning("transit request still running at the deadline")
            continue
        if future.cancelled():
            continue
        try:
            error = future.exception(timeout=0)
        except (CancelledError, TimeoutError):  # cancelled or still running after all
            continue
        if isinstance(error, AccountLimitError):
            logger.info("transit request not sent: %s", error)
            limited.add(key)
        elif isinstance(error, TransitLimitError):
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


def stored_suggestions(
    days: Sequence[RouteDay],
    start_date: date,
    places: Mapping[int, Coordinate],
    *,
    settings: Settings,
    allowed_modes: Sequence[str],
    now: datetime | None = None,
) -> list[TransitLeg]:
    """The answers in the cache for the legs between two visits, for the route assistant (CR-23).

    Google is never asked, so this is safe under the route's row lock (FR-69, NFR-04). Without an
    accommodation given here, no leg from or to it is built (NFR-15). Empty when no key is set.
    """
    key = settings.google_routes_api_key
    if key is None:
        return []
    return suggest_transit(
        days,
        start_date,
        places,
        client=GoogleRoutesClient(key.get_secret_value()),
        cache=get_transit_cache(),
        now=now or clock.utcnow(),
        allowed_modes=allowed_modes,
        cached_only=True,
    ).legs


def fetch_transit_durations(
    db: Session,
    days: Sequence[RouteDay],
    *,
    start_date: date,
    accommodation: Coordinate | None,
    allowed_modes: Sequence[str],
    settings: Settings,
    account: Hashable | None = None,
    now: datetime | None = None,
    day_start: int = DAY_START_MINUTE,
    deadline_seconds: float = 5.0,
    cached_only: bool = False,
) -> tuple[dict[tuple[int, int], int], dict[int, int], dict[int, int]]:
    """Stage-2 Google Transit durations for the motorized legs of a built route (CR-16).

    `cached_only`: only answers already in the transit cache (warmed by generation and the
    route's transit endpoint), with no call to Google: an edit holds the route's row lock and
    must not wait on the network or use the account's daily transit calls (NFR-04).

    Returns `(pair_minutes, from_start_minutes, to_start_minutes)`. When `GOOGLE_ROUTES_API_KEY`
    is not set, returns empty dicts immediately without network I/O (offline tests).
    """
    key = settings.google_routes_api_key
    if key is None or deadline_seconds <= 0.2:
        return {}, {}, {}
    place_ids = sorted(
        {stop.place_id for day in days for stop in day.stops if stop.place_id is not None}
    )
    if not place_ids:
        return {}, {}, {}
    geometry = cast(Place.location, Geometry)
    rows = db.execute(
        select(Place.id, func.ST_Y(geometry), func.ST_X(geometry)).where(Place.id.in_(place_ids))
    ).all()
    places = {pid: Coordinate(lat=lat, lon=lon) for pid, lat, lon in rows}
    client = GoogleRoutesClient(key.get_secret_value())
    result = suggest_transit(
        days,
        start_date,
        places,
        client=client,
        cache=get_transit_cache(),
        calls=get_transit_calls(),
        now=now or clock.utcnow(),
        accommodation=accommodation,
        account=account,
        day_start=day_start,
        allowed_modes=allowed_modes,
        deadline_seconds=deadline_seconds,
        cached_only=cached_only,
    )
    pairs: dict[tuple[int, int], int] = {}
    from_start: dict[int, int] = {}
    to_start: dict[int, int] = {}
    for leg in result.legs:
        if leg.status != "suggested" or leg.suggestion is None:
            continue
        if leg.from_place_id is None and leg.to_place_id is not None:
            from_start[leg.to_place_id] = leg.suggestion.minutes
        elif leg.from_place_id is not None and leg.to_place_id is None:
            to_start[leg.from_place_id] = leg.suggestion.minutes
        elif leg.from_place_id is not None and leg.to_place_id is not None:
            pairs[(leg.from_place_id, leg.to_place_id)] = leg.suggestion.minutes
    return pairs, from_start, to_start
