"""The way of a day's walks and drives along the streets, for the map (FR-80, CR-20).

- The page asks for the day it shows, after the route is shown; it draws straight lines until then
  and for every leg without an answer.
- Consecutive legs of one mode are one OpenRouteService request, usually one to three per day.
- Never asked: a leg whose time is a straight-line estimate, a crossing to, from or between the
  Princes' Islands, and a public transport leg (a car's way would be wrong there).
- A leg already asked is answered from memory for up to a day. The ends of a leg can be where the
  traveler stays, so nothing is written to the database and no position is logged (NFR-15).
"""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from fastapi import Request

from app.candidates.selection import is_princes_island
from app.route_engine.directions import (
    DirectionsClient,
    Shape,
    directions_client_from_settings,
)
from app.route_engine.distance import (
    Coordinate,
    Mode,
    OrsCooldown,
    OrsUnavailableError,
    haversine_meters,
)
from app.route_engine.warning_codes import TRAVEL_ESTIMATED
from app.schemas.route import RouteDay, RouteWarning
from app.schemas.route_paths import LegPath
from app.transit.service import TransitCache

logger = logging.getLogger(__name__)

# The free plan allows 40 Directions requests per minute and 2,000 per day, for every server with
# our key together; HeiGIT may block a key that goes over them often. So this process stops first.
PER_MINUTE = 30
PER_DAY = 1500
MINUTE_SECONDS = 60.0
DAY_SECONDS = 24 * 60 * 60.0
# The whole answer for one day: a request is not started after it.
DEADLINE_SECONDS = 8.0
# The places the free plan takes in one request; a day has far fewer.
MAX_POINTS_PER_REQUEST = 50
# Points kept per leg, so a long drive stays small in memory and in the answer.
MAX_PATH_POINTS = 500
CACHE_MAX_ENTRIES = 1000
# One request to ORS runs at a time; more pages than this do not wait for it, because each waiting
# request keeps one of the API's threads. They keep their straight lines.
MAX_WAITING = 8
# ORS found no street near a point, or no way between two points.
NO_WAY = 404
# Two islands further apart than this need a ferry, as the page says (`isFerryCrossing`).
ISLAND_WALK_METERS = 3200

LegKey = tuple[Mode, Coordinate, Coordinate]


@dataclass(frozen=True)
class _Leg:
    to_position: int
    key: LegKey


class PathLookup:
    """The process's Directions requests: the paths already known, one request at a time, a limit
    per minute and per day, and a pause after a failure. Shared by the requests of one process.

    None in the cache means that ORS has no way for the leg, so it is not asked again.
    """

    def __init__(
        self,
        per_minute: int = PER_MINUTE,
        per_day: int = PER_DAY,
        *,
        max_waiting: int = MAX_WAITING,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.per_minute = per_minute
        self.per_day = per_day
        self.clock = clock
        self.cache = TransitCache[LegKey, Shape | None](max_entries=CACHE_MAX_ENTRIES, clock=clock)
        self._cooldown = OrsCooldown(clock=clock)
        self._sent: deque[float] = deque()  # when each request of the last day was sent
        self._lock = threading.Lock()
        self._places = threading.BoundedSemaphore(max_waiting)

    def find(self, keys: Sequence[LegKey], client: DirectionsClient | None) -> dict[LegKey, Shape]:
        """The paths of the legs that have one. `keys` are in the order of the day."""
        known = self._known(keys)
        if client is not None and len(known) < len(set(keys)):
            deadline = self.clock() + DEADLINE_SECONDS
            if not self._places.acquire(blocking=False):
                logger.info("street paths not asked: too many requests waiting")
            else:
                try:
                    # One at a time: a second page asking for the same day finds the answers.
                    if self._lock.acquire(timeout=DEADLINE_SECONDS):
                        try:
                            self._ask(keys, client, deadline)
                        finally:
                            self._lock.release()
                finally:
                    self._places.release()
            known = self._known(keys)
        return {key: shape for key, shape in known.items() if shape is not None}

    def _known(self, keys: Sequence[LegKey]) -> dict[LegKey, Shape | None]:
        found = {key: self.cache.get(key) for key in keys}
        return {key: shape for key, (hit, shape) in found.items() if hit}

    def _ask(self, keys: Sequence[LegKey], client: DirectionsClient, deadline: float) -> None:
        waiting = deque(_chains([key for key in keys if not self.cache.get(key)[0]]))
        while waiting:
            chain = waiting.popleft()
            left = deadline - self.clock()
            if left <= 0 or self._cooldown.remaining() > 0 or not self._may_send():
                logger.info("street paths not asked: a limit, a pause or the deadline")
                return
            mode = chain[0][0]
            points = [chain[0][1], *(end for _, _, end in chain)]
            try:
                shapes = client.shapes(points, mode, timeout=min(client.timeout, left))
            except OrsUnavailableError as error:
                # The reason only: never a position (NFR-15).
                logger.warning("street paths unavailable (%s) for %d legs", error, len(chain))
                if error.status != NO_WAY:
                    self._cooldown.pause()
                    return
                if len(chain) == 1:
                    self.cache.put(chain[0], None)
                else:  # One leg without a way must not take the others' paths: each one alone.
                    waiting.extendleft([key] for key in reversed(chain))
                continue
            for key, shape in zip(chain, shapes, strict=True):
                self.cache.put(key, _pin_to_pin(key, shape))

    def _may_send(self) -> bool:
        """Counts the request when it is inside both limits."""
        now = self.clock()
        while self._sent and self._sent[0] <= now - DAY_SECONDS:
            self._sent.popleft()
        last_minute = sum(1 for sent in self._sent if sent > now - MINUTE_SECONDS)
        if len(self._sent) >= self.per_day or last_minute >= self.per_minute:
            return False
        self._sent.append(now)
        return True


def _chains(keys: Sequence[LegKey]) -> list[list[LegKey]]:
    """Legs that follow each other in one mode, together; each leg once."""
    chains: list[list[LegKey]] = []
    for key in dict.fromkeys(keys):
        mode, start, _ = key
        if (
            chains
            and chains[-1][-1][0] == mode
            and chains[-1][-1][2] == start
            and len(chains[-1]) < MAX_POINTS_PER_REQUEST - 1
        ):
            chains[-1].append(key)
        else:
            chains.append([key])
    return chains


def _pin_to_pin(key: LegKey, shape: Shape) -> Shape:
    """The shape with the leg's own ends, so the line touches both pins; thinned when long."""
    _, start, end = key
    if len(shape) > MAX_PATH_POINTS - 2:
        step = (len(shape) - 1) / (MAX_PATH_POINTS - 3)
        shape = [shape[round(i * step)] for i in range(MAX_PATH_POINTS - 2)]
    path = [(start.lat, start.lon), *shape, (end.lat, end.lon)]
    return [path[0], *(b for a, b in pairwise(path) if a != b)]


def _rounded(point: Coordinate) -> Coordinate:
    """5 decimals, about 1 m, like the points of a shape."""
    return Coordinate(lat=round(point.lat, 5), lon=round(point.lon, 5))


def _is_ferry(start: Coordinate, end: Coordinate) -> bool:
    """Between the mainland and a Princes' Island, or between two islands (Q-38, Q-79)."""
    on_island = [is_princes_island(point.lat, point.lon) for point in (start, end)]
    return any(on_island) and (
        not all(on_island) or haversine_meters(start, end) > ISLAND_WALK_METERS
    )


def _legs(
    day: RouteDay,
    places: Mapping[int, Coordinate],
    accommodation: Coordinate | None,
    warnings: Sequence[RouteWarning],
    transit_trip: bool,
) -> list[_Leg]:
    """The day's legs to ask about: to each visit, and to the accommodation (CR-16)."""
    estimated = {
        w.position for w in warnings if w.code == TRAVEL_ESTIMATED and w.day == day.day_number
    }
    legs: list[_Leg] = []
    last = accommodation
    for stop in day.stops:
        if stop.kind == "meal":
            continue
        if stop.kind == "accommodation":
            here = accommodation
        else:
            here = None if stop.place_id is None else places.get(stop.place_id)
        start, last = last, here
        mode = stop.travel_mode
        if start is None or here is None or mode is None or stop.position in estimated:
            continue
        # On a trip by public transport, a leg that is not walked is stored as "driving".
        if transit_trip and mode == "driving":
            continue
        if _is_ferry(start, here) or _rounded(start) == _rounded(here):
            continue
        legs.append(_Leg(stop.position, (mode, _rounded(start), _rounded(here))))
    return legs


def street_paths(
    day: RouteDay,
    places: Mapping[int, Coordinate],
    *,
    client: DirectionsClient | None,
    lookup: PathLookup,
    accommodation: Coordinate | None = None,
    warnings: Sequence[RouteWarning] = (),
    transit_trip: bool = False,
) -> list[LegPath]:
    """The way of each leg of the day that has one; the map draws the others as straight lines.

    Implements FR-80 (CR-20), NFR-04 and NFR-15; information only, the route does not change.
    """
    legs = _legs(day, places, accommodation, warnings, transit_trip)
    found = lookup.find([leg.key for leg in legs], client)
    return [
        LegPath(to_position=leg.to_position, path=found[leg.key])
        for leg in legs
        if leg.key in found
    ]


_LOOKUP = PathLookup()
_LOOKUP.cache.sweep_every(name="street-paths-cache-sweep")


def get_path_lookup() -> PathLookup:
    """The process's lookup; tests replace it with a new one."""
    return _LOOKUP


def get_directions_client(request: Request) -> DirectionsClient | None:
    """The Directions client, or None without `ORS_API_KEY`; tests replace it with a fake."""
    return directions_client_from_settings(request.app.state.settings)
