"""Distance service: walking and driving times between places, cached in `travel_times`.

Implements FR-31 and FR-32, WBS-5.1 (DatabaseSchema.md §3.4, Q-09b; ProjectPlan R-08).

- Times come from the OpenRouteService (ORS) matrix API, one request for all missing pairs.
- Results are cached per (origin, destination, mode), so a pair is never asked twice. Only one
  request at a time stores them; another one uses its own times and leaves the storing to a later
  request, so two requests never wait for each other's rows (NFR-04, #151).
- When ORS is not available (no key, timeout, 429, 5xx, bad answer) or cannot route a pair, a
  straight-line (Haversine) estimate is used and stored with `source = 'straight_line'`. Such rows
  are temporary: the next call asks ORS for those pairs again. Callers turn an estimate into a
  warning code (`TravelEstimate.estimated`), so it never looks exact.
- Legs from the accommodation are not cached, because the accommodation is not a place.
- A leg between the Princes' Islands and the mainland is a ferry, which ORS does not route: it is
  always a straight-line estimate, never asked from ORS and never stored (FR-22, Q-38, Q-79).

The ORS API key is sent only in the `Authorization` header and is never logged.
"""

import http.client
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.candidates.selection import is_princes_island
from app.core.config import Settings
from app.models import Place, TravelTime

logger = logging.getLogger(__name__)

Mode = Literal["walking", "driving"]
Source = Literal["ors", "straight_line"]

ORS_PROFILES: dict[Mode, str] = {"walking": "foot-walking", "driving": "driving-car"}
# NFR-01 (#25): seconds ORS may stay silent before we give up (urllib applies it to the connect
# and to each read, not to the whole request), and after a transient failure ORS is skipped for a
# while, so a hanging ORS costs one timeout per validation, not four.
ORS_TIMEOUT_SECONDS = 5.0
ORS_COOLDOWN_SECONDS = 60.0

# The transaction-level advisory lock of the request that stores travel times (any fixed number).
STORE_LOCK = 5_131

EARTH_RADIUS_METERS = 6_371_008.8  # mean Earth radius (IUGG)

# (url, headers, body, timeout seconds) -> response body; raises OrsUnavailableError.
PostJson = Callable[[str, dict[str, str], bytes, float], bytes]


@dataclass(frozen=True)
class StraightLine:
    """The straight-line fallback of BR-11 (R-08; approved 6 Nov, Q-22).

    The defaults are BR-11's values; `straight_line_from_settings` reads them from the settings,
    where the PO can change them before the demo without a release, like the day plan times (#51).
    """

    detour: float = 1.3  # streets are longer than the straight line
    walking_kmh: float = 5.0
    driving_kmh: float = 25.0  # city traffic

    def __post_init__(self) -> None:
        """The same rules as the settings: finite values, a detour of at least 1 and speeds
        above 0, so an estimate never divides by zero or overflows (review of #94)."""
        values = (self.detour, self.walking_kmh, self.driving_kmh)
        if not all(math.isfinite(v) for v in values):
            raise ValueError(f"StraightLine values must be finite, got {values}")
        if self.detour < 1 or self.walking_kmh <= 0 or self.driving_kmh <= 0:
            raise ValueError(
                f"StraightLine needs a detour of at least 1 and speeds above 0, got {values}"
            )

    def kmh(self, mode: Mode) -> float:
        """The speed of a mode in km/h: walking or driving (BR-11, FR-32)."""
        return self.walking_kmh if mode == "walking" else self.driving_kmh


BR_11_STRAIGHT_LINE = StraightLine()


def straight_line_from_settings(settings: Settings) -> StraightLine:
    """BR-11's straight-line values from the settings. Implements FR-32 (BR-11)."""
    return StraightLine(
        detour=settings.straight_line_detour,
        walking_kmh=settings.straight_line_walking_kmh,
        driving_kmh=settings.straight_line_driving_kmh,
    )


@dataclass(frozen=True)
class Coordinate:
    lat: float
    lon: float


@dataclass(frozen=True)
class TravelEstimate:
    """One leg. `source = 'straight_line'` means an estimate that needs a warning (Q-09b)."""

    duration_seconds: int
    distance_meters: int
    source: Source

    @property
    def minutes(self) -> int:
        """Whole minutes, rounded up, so a planned timeline is never too tight."""
        return math.ceil(self.duration_seconds / 60)

    @property
    def estimated(self) -> bool:
        return self.source == "straight_line"


SAME_PLACE = TravelEstimate(0, 0, "ors")


class OrsUnavailableError(Exception):
    """ORS did not give a usable answer. The message is a short reason without secrets.

    `transient` is True for a timeout, a network error, 429 or 5xx: waiting may help, so ORS is
    paused (#25). A refused request (other 4xx) or a malformed answer is not transient.
    `status` is the HTTP status of ORS's refusal, if it answered with one.
    """

    def __init__(self, reason: str, *, transient: bool = True, status: int | None = None) -> None:
        super().__init__(reason)
        self.transient = transient
        self.status = status


class OrsCooldown:
    """After a transient failure, skip ORS for `seconds`. Implements NFR-01 (#25).

    The pause is kept in memory and shared by the clients of one process (Rotala runs one API
    process), so the four requests of one validation, and the validations right after it, use
    straight-line estimates at once instead of waiting for a timeout each.
    """

    def __init__(
        self, seconds: float = ORS_COOLDOWN_SECONDS, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.seconds = seconds
        self._clock = clock
        self._until = 0.0
        self._lock = threading.Lock()

    def remaining(self) -> float:
        """Seconds until ORS may be asked again; 0 when it may be asked now."""
        with self._lock:
            return max(0.0, self._until - self._clock())

    def pause(self) -> None:
        with self._lock:
            self._until = self._clock() + self.seconds


_SHARED_COOLDOWN = OrsCooldown()


# --- Straight-line estimate --------------------------------------------------------------------


def haversine_meters(a: Coordinate, b: Coordinate) -> float:
    """Great-circle distance in metres. Implements FR-32 (R-08 fallback)."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a.lat, a.lon, b.lat, b.lon))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(h))


def straight_line_estimate(
    a: Coordinate, b: Coordinate, mode: Mode, values: StraightLine = BR_11_STRAIGHT_LINE
) -> TravelEstimate:
    """Estimate a leg from the straight-line distance. Implements FR-32 (BR-11, Q-09b)."""
    meters = haversine_meters(a, b) * values.detour
    meters_per_second = values.kmh(mode) * 1000 / 3600
    return TravelEstimate(round(meters / meters_per_second), round(meters), "straight_line")


# --- ORS client --------------------------------------------------------------------------------


def urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    """POST with the standard library (no new dependency, Q-24); failures become short reasons."""
    # The URL is always https: OrsClient rejects other base URLs.
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.read()
    except urllib.error.HTTPError as error:
        transient = error.code == 429 or error.code >= 500
        raise OrsUnavailableError(
            f"HTTP {error.code}", transient=transient, status=error.code
        ) from None
    except TimeoutError:
        raise OrsUnavailableError("timeout") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        # HTTPException: a connection dropped mid-answer (IncompleteRead) or a broken status line.
        raise OrsUnavailableError("network error") from None


def _chunks(items: Sequence[int], size: int) -> Iterable[Sequence[int]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


class OrsClient:
    """OpenRouteService matrix API (EI-03). Implements FR-31.

    `post` is the HTTP call; tests pass a fake, so CI never calls the real ORS (R-08).

    Production code builds its clients with `ors_client_from_settings`, which gives them the
    shared pause after a failure (#25). A client built directly gets a pause of its own, which is
    what tests need, but then the requests of one validation do not share it.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.heigit.org/openrouteservice",
        max_elements: int = 3500,
        timeout: float = ORS_TIMEOUT_SECONDS,
        post: PostJson = urllib_post,
        cooldown: OrsCooldown | None = None,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("the ORS base URL must start with https://")
        if max_elements < 1:
            raise ValueError("max_elements must be at least 1")
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_elements = max_elements
        self.timeout = timeout
        self._post = post
        self._cooldown = cooldown if cooldown is not None else OrsCooldown()

    def __repr__(self) -> str:
        return f"OrsClient(base_url={self.base_url!r}, max_elements={self.max_elements})"

    def matrix(
        self,
        locations: Sequence[Coordinate],
        sources: Sequence[int],
        destinations: Sequence[int],
        mode: Mode,
    ) -> list[list[TravelEstimate | None]]:
        """Times from each source to each destination (indexes into `locations`).

        Returns one row per source; an entry is None when ORS found no route for that pair.
        Requests over `max_elements` (sources x destinations) are split. Raises
        OrsUnavailableError when any request fails, and without asking ORS while it is paused
        after a transient failure (#25).
        """
        if not sources or not destinations:
            return []
        wait = self._cooldown.remaining()
        if wait > 0:
            raise OrsUnavailableError(f"skipped for {math.ceil(wait)} s after a failure")
        rows: list[list[TravelEstimate | None]] = [[] for _ in sources]
        destination_size = min(len(destinations), self.max_elements)
        source_size = max(1, self.max_elements // destination_size)
        for destination_chunk in _chunks(destinations, destination_size):
            row_index = 0
            for source_chunk in _chunks(sources, source_size):
                try:
                    part = self._request(locations, source_chunk, destination_chunk, mode)
                except OrsUnavailableError as error:
                    if error.transient:
                        self._cooldown.pause()
                    raise
                for row in part:
                    rows[row_index].extend(row)
                    row_index += 1
        return rows

    def _request(
        self,
        locations: Sequence[Coordinate],
        sources: Sequence[int],
        destinations: Sequence[int],
        mode: Mode,
    ) -> list[list[TravelEstimate | None]]:
        used = list(dict.fromkeys([*sources, *destinations]))  # only the locations needed
        position = {index: i for i, index in enumerate(used)}
        body = {
            "locations": [[locations[i].lon, locations[i].lat] for i in used],  # ORS: [lon, lat]
            "sources": [position[i] for i in sources],
            "destinations": [position[i] for i in destinations],
            "metrics": ["duration", "distance"],
            "units": "m",
        }
        headers = {
            "Authorization": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        url = f"{self.base_url}/v2/matrix/{ORS_PROFILES[mode]}"
        raw = self._post(url, headers, json.dumps(body).encode(), self.timeout)
        return _parse_matrix(raw, len(sources), len(destinations))


def _parse_matrix(
    raw: bytes, n_sources: int, n_destinations: int
) -> list[list[TravelEstimate | None]]:
    try:
        answer = json.loads(raw)
        durations = answer["durations"]
        distances = answer["distances"]
    except (ValueError, TypeError, KeyError):
        raise OrsUnavailableError("unexpected answer", transient=False) from None
    if not _is_grid(durations, n_sources, n_destinations) or not _is_grid(
        distances, n_sources, n_destinations
    ):
        raise OrsUnavailableError("unexpected answer", transient=False)
    rows: list[list[TravelEstimate | None]] = []
    for duration_row, distance_row in zip(durations, distances, strict=True):
        row: list[TravelEstimate | None] = []
        for seconds, meters in zip(duration_row, distance_row, strict=True):
            if seconds is None or meters is None:
                row.append(None)
            else:
                row.append(TravelEstimate(round(seconds), round(meters), "ors"))
        rows.append(row)
    return rows


def _is_grid(value: object, n_rows: int, n_columns: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) == n_rows
        and all(
            isinstance(row, list)
            and len(row) == n_columns
            and all(
                v is None or (isinstance(v, int | float) and not isinstance(v, bool) and v >= 0)
                for v in row
            )
            for row in value
        )
    )


def ors_client_from_settings(settings: Settings) -> OrsClient | None:
    """The ORS client, or None without an API key (then only estimates are used)."""
    if settings.ors_api_key is None:
        return None
    return OrsClient(
        api_key=settings.ors_api_key.get_secret_value(),
        base_url=settings.ors_base_url,
        max_elements=settings.ors_matrix_max_elements,
        timeout=settings.ors_timeout_seconds,
        cooldown=_SHARED_COOLDOWN,
    )


# --- Cached matrix -----------------------------------------------------------------------------


def _coordinates(session: Session, place_ids: Sequence[int]) -> dict[int, Coordinate]:
    geometry = cast(Place.location, Geometry)
    rows = session.execute(
        select(Place.id, func.ST_Y(geometry), func.ST_X(geometry)).where(Place.id.in_(place_ids))
    )
    found = {place_id: Coordinate(lat=lat, lon=lon) for place_id, lat, lon in rows}
    missing = [place_id for place_id in place_ids if place_id not in found]
    if missing:
        raise LookupError(f"unknown place ids: {missing}")
    return found


def _ask_ors(
    client: OrsClient | None,
    locations: Sequence[Coordinate],
    sources: Sequence[int],
    destinations: Sequence[int],
    mode: Mode,
    n_pairs: int,
) -> list[list[TravelEstimate | None]] | None:
    """The ORS rows, or None after logging why ORS cannot be used."""
    if client is None:
        logger.info("No ORS API key; using straight-line estimates for %d pairs", n_pairs)
        return None
    try:
        return client.matrix(locations, sources, destinations, mode)
    except OrsUnavailableError as error:
        logger.warning(
            "ORS unavailable (%s); using straight-line estimates for %d pairs", error, n_pairs
        )
        return None


def get_travel_matrix(
    session: Session,
    place_ids: Sequence[int],
    mode: Mode,
    client: OrsClient | None,
    *,
    straight_line: StraightLine = BR_11_STRAIGHT_LINE,
) -> dict[tuple[int, int], TravelEstimate]:
    """Travel estimates for every ordered pair of the given places, including (p, p) = 0.

    Implements FR-31 and FR-32 (DatabaseSchema.md §3.4, Q-09b, R-08). Cached ORS rows are reused;
    missing pairs and temporary straight-line rows are asked from ORS in one matrix request
    (split if too large). Pairs ORS cannot answer get a straight-line estimate, stored as
    `straight_line`, with the values of `straight_line` (BR-11). The rows are written in the
    session's transaction, unless another request is storing some (`_store`); the caller commits.
    Raises LookupError for an unknown place id.

    A leg between the Princes' Islands and the mainland is always a straight-line estimate, not
    asked from ORS and not stored, also when an older ORS row exists (FR-22, Q-79).
    """
    ids = list(dict.fromkeys(place_ids))
    result: dict[tuple[int, int], TravelEstimate] = {(p, p): SAME_PLACE for p in ids}
    if len(ids) < 2:
        return result

    coordinates = _coordinates(session, ids)
    on_island = {p: _on_island(coordinates[p]) for p in ids}
    for o in ids:
        for d in ids:
            if on_island[o] != on_island[d]:
                result[(o, d)] = straight_line_estimate(
                    coordinates[o], coordinates[d], mode, straight_line
                )
    cached = session.scalars(
        select(TravelTime).where(
            TravelTime.mode == mode,
            TravelTime.origin_place_id.in_(ids),
            TravelTime.destination_place_id.in_(ids),
            TravelTime.source == "ors",
        )
    )
    for row in cached:
        if on_island[row.origin_place_id] != on_island[row.destination_place_id]:
            continue  # an island leg stays an estimate
        result[(row.origin_place_id, row.destination_place_id)] = TravelEstimate(
            row.duration_seconds, row.distance_meters, "ors"
        )
    missing = [(o, d) for o in ids for d in ids if o != d and (o, d) not in result]
    if not missing:
        return result

    # One request per side of the water, so that no crossing goes to ORS (review of #126).
    new: dict[tuple[int, int], TravelEstimate] = {}
    for side in (False, True):
        pairs = [(o, d) for o, d in missing if on_island[o] == side]
        if pairs:
            new |= _routed(pairs, coordinates, mode, client, straight_line)
    _store(session, new, mode)
    result.update(new)
    return result


def _routed(
    pairs: Sequence[tuple[int, int]],
    coordinates: dict[int, Coordinate],
    mode: Mode,
    client: OrsClient | None,
    straight_line: StraightLine,
) -> dict[tuple[int, int], TravelEstimate]:
    """The pairs from one ORS matrix request; a pair ORS cannot answer is an estimate (FR-32)."""
    origins = list(dict.fromkeys(o for o, _ in pairs))
    destinations = list(dict.fromkeys(d for _, d in pairs))
    involved = list(dict.fromkeys([*origins, *destinations]))
    index = {place_id: i for i, place_id in enumerate(involved)}
    rows = _ask_ors(
        client,
        [coordinates[p] for p in involved],
        [index[o] for o in origins],
        [index[d] for d in destinations],
        mode,
        len(pairs),
    )
    row_of = {o: i for i, o in enumerate(origins)}
    column_of = {d: i for i, d in enumerate(destinations)}
    return {
        (o, d): (rows[row_of[o]][column_of[d]] if rows is not None else None)
        or straight_line_estimate(coordinates[o], coordinates[d], mode, straight_line)
        for o, d in pairs
    }


def _store(session: Session, legs: dict[tuple[int, int], TravelEstimate], mode: Mode) -> None:
    """Cache the legs, unless another transaction that is still open has stored some.

    A request keeps its row locks until it commits and stores in several statements (walking and
    driving, then the candidates of a repair). Two requests could so lock the same rows in opposite
    order, and PostgreSQL would stop one with a deadlock: a 503 for that traveler. The order of the
    rows in one statement cannot prevent that. This is only a cache, so the second one skips it.
    """
    if not session.scalar(select(func.pg_try_advisory_xact_lock(STORE_LOCK))):
        logger.info("Another request is storing travel times; %d pairs not cached", len(legs))
        return
    statement = insert(TravelTime).values(
        [
            {
                "origin_place_id": o,
                "destination_place_id": d,
                "mode": mode,
                "duration_seconds": leg.duration_seconds,
                "distance_meters": leg.distance_meters,
                "source": leg.source,
            }
            for (o, d), leg in legs.items()
        ]
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["origin_place_id", "destination_place_id", "mode"],
            set_={
                "duration_seconds": statement.excluded.duration_seconds,
                "distance_meters": statement.excluded.distance_meters,
                "source": statement.excluded.source,
                "fetched_at": func.now(),
            },
            # A routed time is never replaced by an estimate (a parallel request may have stored
            # it after this one found the pair missing).
            where=(TravelTime.source == "straight_line") | (statement.excluded.source == "ors"),
        )
    )


def get_travel_from_point(
    session: Session,
    origin: Coordinate,
    place_ids: Sequence[int],
    mode: Mode,
    client: OrsClient | None,
    *,
    straight_line: StraightLine = BR_11_STRAIGHT_LINE,
) -> dict[int, TravelEstimate]:
    """Travel estimates from a point (the accommodation) to each place; never cached.

    Implements FR-31 (DatabaseSchema.md §3.4: the accommodation is not a place). Falls back to
    straight-line estimates like `get_travel_matrix`; a leg between the Princes' Islands and the
    mainland is always one, not asked from ORS (FR-22, Q-79).
    """
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    coordinates = _coordinates(session, ids)
    origin_on_island = _on_island(origin)
    routed = [p for p in ids if _on_island(coordinates[p]) == origin_on_island]
    rows = (
        _ask_ors(
            client,
            [origin, *(coordinates[p] for p in routed)],
            [0],
            list(range(1, len(routed) + 1)),
            mode,
            len(routed),
        )
        if routed
        else None
    )
    answers = {p: rows[0][i] for i, p in enumerate(routed)} if rows is not None else {}
    return {
        p: answers.get(p) or straight_line_estimate(origin, coordinates[p], mode, straight_line)
        for p in ids
    }


def get_travel_to_point(
    session: Session,
    place_ids: Sequence[int],
    destination: Coordinate,
    mode: Mode,
    client: OrsClient | None,
    *,
    straight_line: StraightLine = BR_11_STRAIGHT_LINE,
) -> dict[int, TravelEstimate]:
    """Travel estimates from each place to a point (the accommodation); never cached.

    Implements FR-31 and CR-16 (midday hotel breaks and end-of-day returns). Falls back to
    straight-line estimates like `get_travel_from_point`; a leg between the Princes' Islands and
    the mainland is always one, not asked from ORS (FR-22, Q-79).
    """
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    coordinates = _coordinates(session, ids)
    dest_on_island = _on_island(destination)
    routed = [p for p in ids if _on_island(coordinates[p]) == dest_on_island]
    rows = (
        _ask_ors(
            client,
            [destination, *(coordinates[p] for p in routed)],
            list(range(1, len(routed) + 1)),
            [0],
            mode,
            len(routed),
        )
        if routed
        else None
    )
    answers = {p: rows[i][0] for i, p in enumerate(routed)} if rows is not None else {}
    return {
        p: answers.get(p)
        or straight_line_estimate(coordinates[p], destination, mode, straight_line)
        for p in ids
    }


def _on_island(point: Coordinate) -> bool:
    return is_princes_island(point.lat, point.lon)
