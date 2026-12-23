"""Google Routes API client for transit suggestions (FR-69, R17 #177).

One `computeRoutes` request with `travelMode: TRANSIT` per leg, with a field mask of only the
fields the page shows (that keeps the request in the Essentials SKU: check the SKU before adding
a field). The key goes in a header, never in the URL or a log. `https_post` talks to Google with
`http.client` directly: no proxy from the environment, no redirect followed (the header never goes
to another host), and one deadline for the whole exchange, so an answer that trickles in slowly is
cut off. The answer is not trusted: at most `MAX_ANSWER_BYTES`, at most `MAX_STEPS` steps, every
field the right type, durations, names and polylines checked (`polyline.py`); anything else makes
the leg unavailable, and an answer that is not a route answer (an error body with HTTP 200) is not
taken for "no transit".

The client sends through `TRANSPORT` unless it is given its own `post`; `tests/conftest.py`
replaces `TRANSPORT` with a guard, so no test can reach Google even with a key.
"""

import contextlib
import http.client
import json
import math
import re
import socket
import threading
import urllib.parse
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

from app.route_engine.distance import Coordinate
from app.schemas.transit import TransitLine, TransitSuggestion
from app.transit.polyline import decode_polyline

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
TIMEOUT_SECONDS = 5.0
# A transit answer with its polylines is a few tens of kB.
MAX_ANSWER_BYTES = 1_000_000
MAX_STEPS = 300
# Longer than any trip in a city: an answer above it is not believed.
MAX_SECONDS = 24 * 60 * 60
MAX_NAME_CHARS = 100
# Stop names as on the signs (Gülhane, Karaköy).
LANGUAGE = "tr"
_READ_CHUNK = 64 * 1024
# Plain HTTP only to this machine (the tests' local servers); Google is always HTTPS.
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}

_STEP = "routes.legs.steps"
_DETAILS = f"{_STEP}.transitDetails"
FIELD_MASK = ",".join(
    (
        "routes.duration",
        "routes.distanceMeters",
        f"{_STEP}.travelMode",
        f"{_STEP}.staticDuration",
        f"{_STEP}.polyline.encodedPolyline",
        f"{_DETAILS}.transitLine.nameShort",
        f"{_DETAILS}.transitLine.name",
        f"{_DETAILS}.transitLine.vehicle.type",
        f"{_DETAILS}.transitLine.color",
        f"{_DETAILS}.stopDetails.departureStop.name",
        f"{_DETAILS}.stopDetails.arrivalStop.name",
        f"{_DETAILS}.stopCount",
    )
)

_DURATION = re.compile(r"^(\d+(?:\.\d+)?)s$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_GOOGLE_TRANSIT_MODES = frozenset({"SUBWAY", "LIGHT_RAIL", "TRAIN", "RAIL", "BUS"})
_METRO_AND_TRAIN = frozenset(
    {"SUBWAY", "METRO_RAIL", "COMMUTER_TRAIN", "HEAVY_RAIL", "RAIL", "TRAIN", "FUNICULAR"}
)
_MODE_VEHICLES: dict[str, frozenset[str]] = {
    # In Istanbul, travelers treat Metro (M1-M11), Marmaray (COMMUTER_TRAIN/HEAVY_RAIL) and
    # funiculars (F1/F2/F4) as one unified metro/train network.
    "SUBWAY": _METRO_AND_TRAIN,
    "TRAIN": _METRO_AND_TRAIN,
    "LIGHT_RAIL": frozenset({"LIGHT_RAIL", "TRAM", "FUNICULAR", "CABLE_CAR", "GONDOLA_LIFT"}),
    "RAIL": _METRO_AND_TRAIN | frozenset({"LIGHT_RAIL", "TRAM", "CABLE_CAR", "GONDOLA_LIFT"}),
    "BUS": frozenset({"BUS", "TROLLEYBUS"}),
    "FERRY": frozenset({"FERRY"}),
}


def _google_allowed_modes(allowed_modes: Sequence[str]) -> list[str]:
    """Map Rotala's modes to valid Google Routes `TransitTravelMode` values.
    Treats `SUBWAY` and `TRAIN` as one unified metro/Marmaray group, and omits `FERRY`
    (not a Google Routes enum; enforced server-side when filtering alternatives).
    """
    if "FERRY" in allowed_modes:
        # Google has no FERRY enum; sending non-ferry enums would bias Google away from ferries.
        return []
    out: list[str] = []
    for mode in allowed_modes:
        if mode in ("SUBWAY", "TRAIN"):
            for m in ("SUBWAY", "TRAIN"):
                if m not in out:
                    out.append(m)
        elif mode in _GOOGLE_TRANSIT_MODES and mode not in out:
            out.append(mode)
    return out


def _matches_modes(suggestion: TransitSuggestion, allowed_modes: Sequence[str]) -> bool:
    if not allowed_modes:
        return True
    if not suggestion.lines:
        return False
    # Choosing "ferry only" in Istanbul means preferring routes that include a ferry ride
    # (inland stops still need a feeder metro/bus/tram to reach the pier).
    if tuple(allowed_modes) == ("FERRY",):
        return any(line.vehicle == "FERRY" for line in suggestion.lines)
    allowed_vehicles: set[str] = set()
    for mode in allowed_modes:
        allowed_vehicles.update(_MODE_VEHICLES.get(mode, (mode,)))
    return all(line.vehicle in allowed_vehicles for line in suggestion.lines)


# (url, headers, body, timeout seconds) -> response body; raises TransitUnavailableError.
PostJson = Callable[[str, dict[str, str], bytes, float], bytes]


class TransitUnavailableError(Exception):
    """Google could not be asked or its answer could not be read; a short reason, never the
    answer itself."""


class TransitLimitError(TransitUnavailableError):
    """Google refused the request because the project's quota or rate limit is reached (429)."""


class TransitClient(Protocol):
    def transit(
        self,
        origin: Coordinate,
        destination: Coordinate,
        departure: datetime,
        *,
        timeout: float,
        allowed_modes: Sequence[str] = (),
    ) -> TransitSuggestion | None: ...


def _connection(url: str, timeout: float) -> tuple[http.client.HTTPConnection, str]:
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname
    if host is None or not (
        parts.scheme == "https" or (parts.scheme == "http" and host in _LOOPBACK)
    ):
        raise TransitUnavailableError("not an HTTPS address")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    if parts.scheme == "https":
        return http.client.HTTPSConnection(host, parts.port, timeout=timeout), path
    return http.client.HTTPConnection(host, parts.port, timeout=timeout), path


def _read(response: http.client.HTTPResponse, cut: threading.Event) -> bytes:
    """The body, at most MAX_ANSWER_BYTES; each read returns what one receive brought, so the
    deadline is checked between them."""
    chunks: list[bytes] = []
    size = 0
    while not cut.is_set():
        chunk = response.read1(_READ_CHUNK)
        if not chunk:
            # read1 does not complain when the connection ends before Content-Length.
            if response.length:
                raise http.client.IncompleteRead(b"".join(chunks), response.length)
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_ANSWER_BYTES:
            raise TransitUnavailableError("answer too large")
        chunks.append(chunk)
    raise TransitUnavailableError("timeout")


def https_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    """POST with the standard library (no new dependency); failures become short reasons.

    `timeout` bounds the whole exchange, not only each socket operation: when it runs out the
    socket is shut down, so a slow trickle cannot keep the call alive. A redirect is an error
    (`HTTP 3xx`), 429 is `TransitLimitError`, and an answer above `MAX_ANSWER_BYTES` is not read.
    """
    connection, path = _connection(url, timeout)
    cut = threading.Event()

    def shut() -> None:
        cut.set()
        sock = connection.sock
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

    watchdog = threading.Timer(timeout, shut)
    watchdog.daemon = True
    watchdog.start()
    try:
        connection.request("POST", path, body=body, headers=headers)
        response = connection.getresponse()
        if response.status == 429:
            raise TransitLimitError("HTTP 429")
        if response.status != 200:
            raise TransitUnavailableError(f"HTTP {response.status}")
        raw = _read(response, cut)
    except TransitUnavailableError:
        raise
    except TimeoutError:
        raise TransitUnavailableError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise TransitUnavailableError("timeout" if cut.is_set() else "network error") from None
    finally:
        watchdog.cancel()
        connection.close()
    if cut.is_set():
        raise TransitUnavailableError("timeout")
    return raw


# What every client without its own `post` sends through (tests replace it with a guard).
TRANSPORT: PostJson = https_post


def _seconds(value: object) -> float:
    match = _DURATION.match(value) if isinstance(value, str) else None
    if match is None or float(match.group(1)) > MAX_SECONDS:
        raise TransitUnavailableError("unreadable duration")
    return float(match.group(1))


def _minutes(seconds: float) -> int:
    return math.floor(seconds / 60 + 0.5)


def _unexpected() -> TransitUnavailableError:
    return TransitUnavailableError("unexpected answer")


def _object(value: object, *, optional: bool = False) -> dict[str, Any]:
    """A part of the answer that must be an object; a missing optional one is empty."""
    if optional and value is None:
        return {}
    if not isinstance(value, dict):
        raise _unexpected()
    return value


def _list(value: object) -> list[Any]:
    """A list of the answer; missing is empty, anything else is not believed."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise _unexpected()
    return value


def _count(value: object) -> int | None:
    if value is None:
        return None
    # bool is an int in Python, but true is no count.
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _unexpected()
    return value


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _unexpected()
    return value.strip()[:MAX_NAME_CHARS] or None


def _path(step: dict[str, Any]) -> list[tuple[float, float]]:
    encoded = _object(step.get("polyline"), optional=True).get("encodedPolyline")
    if encoded is None:
        return []
    if not isinstance(encoded, str):
        raise _unexpected()
    try:
        return decode_polyline(encoded)
    except ValueError:
        raise TransitUnavailableError("unreadable polyline") from None


def _name(stop: object) -> str | None:
    return _text(_object(stop, optional=True).get("name"))


def _line(step: dict[str, Any], seconds: float) -> TransitLine:
    details = _object(step.get("transitDetails"), optional=True)
    line = _object(details.get("transitLine"), optional=True)
    stops = _object(details.get("stopDetails"), optional=True)
    color = _text(line.get("color"))
    return TransitLine(
        name=_text(line.get("nameShort")) or _text(line.get("name")),
        vehicle=_text(_object(line.get("vehicle"), optional=True).get("type")),
        # The page puts the color into the map's style; only #rrggbb gets there.
        color=color if color is not None and _COLOR.match(color) else None,
        from_stop=_name(stops.get("departureStop")),
        to_stop=_name(stops.get("arrivalStop")),
        stop_count=_count(details.get("stopCount")),
        minutes=_minutes(seconds),
        path=_path(step),
    )


def parse_answer(raw: bytes, *, allowed_modes: Sequence[str] = ()) -> TransitSuggestion | None:
    """The first route of Google's answer matching `allowed_modes` (or the first route when none
    are restricted); None when Google found no matching route (`{}` or no routes).

    Google treats `transitPreferences.allowedTravelModes` as a soft preference and may still
    return bus routes as a fallback; when `allowed_modes` is set, every returned alternative is
    checked and routes using disallowed vehicles are discarded (CR-16).

    Raises TransitUnavailableError for an answer it cannot read or trust, including one with any
    field other than `routes` (an error body sent with HTTP 200 is not "no transit").
    """
    if len(raw) > MAX_ANSWER_BYTES:
        raise TransitUnavailableError("answer too large")
    try:
        answer = json.loads(raw)
    except (ValueError, RecursionError):
        raise TransitUnavailableError("not JSON") from None
    try:
        return _suggestion(answer, allowed_modes=allowed_modes)
    except ValueError:  # a model's check, e.g. a value Pydantic refuses
        raise _unexpected() from None


def _suggestion(answer: object, *, allowed_modes: Sequence[str] = ()) -> TransitSuggestion | None:
    # The field mask asks only for `routes`; anything else is not an answer to this request.
    if not isinstance(answer, dict) or set(answer) - {"routes"}:
        raise _unexpected()
    routes = _list(answer.get("routes"))
    if not routes:
        return None
    if not allowed_modes:
        return _parse_route(_object(routes[0]))
    walk_only: TransitSuggestion | None = None
    for item in routes:
        parsed = _parse_route(_object(item))
        if _matches_modes(parsed, allowed_modes):
            return parsed
        if not parsed.lines and walk_only is None:
            walk_only = parsed
    return walk_only


def _parse_route(route: dict[str, Any]) -> TransitSuggestion:
    total = _seconds(route.get("duration"))
    walking = 0.0
    lines: list[TransitLine] = []
    # Walking steps next to each other make one walk; a ride ends it.
    walks: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    steps_read = 0
    for leg in _list(route.get("legs")):
        for item in _list(_object(leg).get("steps")):
            steps_read += 1
            if steps_read > MAX_STEPS:
                raise TransitUnavailableError("too many steps")
            step = _object(item)
            seconds = _seconds(step.get("staticDuration", "0s"))
            mode = step.get("travelMode")
            if mode is not None and not isinstance(mode, str):
                raise _unexpected()
            if mode == "TRANSIT":
                lines.append(_line(step, seconds))
                if current:
                    walks.append(current)
                current = []
                continue
            walking += seconds
            for point in _path(step):
                if not current or current[-1] != point:
                    current.append(point)
    if current:
        walks.append(current)
    return TransitSuggestion(
        minutes=_minutes(total),
        walking_minutes=_minutes(walking),
        distance_meters=_count(route.get("distanceMeters")),
        lines=lines,
        walks=[walk for walk in walks if len(walk) > 1],
    )


def _location(point: Coordinate) -> dict[str, Any]:
    return {"location": {"latLng": {"latitude": point.lat, "longitude": point.lon}}}


class GoogleRoutesClient:
    """Transit routes from Google Routes `computeRoutes` (information only, never stored)."""

    def __init__(
        self, api_key: str, *, timeout: float = TIMEOUT_SECONDS, post: PostJson | None = None
    ) -> None:
        if not api_key.strip():
            raise ValueError("the Google Routes client needs an API key")
        self._api_key = api_key
        self.timeout = timeout
        self._post = post

    def __repr__(self) -> str:
        return f"GoogleRoutesClient(timeout={self.timeout!r})"

    def transit(
        self,
        origin: Coordinate,
        destination: Coordinate,
        departure: datetime,
        *,
        timeout: float | None = None,
        allowed_modes: Sequence[str] = (),
    ) -> TransitSuggestion | None:
        """The transit route at `departure`, None when there is none; `timeout` shortens the
        client's own (the time the caller's deadline leaves). Optional `allowed_modes` passes
        Google Routes `transitPreferences.allowedTravelModes` (CR-16).

        Raises TransitUnavailableError when the request fails or the answer cannot be read.
        """
        if departure.tzinfo is None:
            raise ValueError("the departure needs a time zone")
        body: dict[str, Any] = {
            "origin": _location(origin),
            "destination": _location(destination),
            "travelMode": "TRANSIT",
            "departureTime": departure.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "languageCode": LANGUAGE,
            "computeAlternativeRoutes": bool(allowed_modes),
        }
        google_modes = _google_allowed_modes(allowed_modes)
        if google_modes:
            body["transitPreferences"] = {"allowedTravelModes": google_modes}
        headers = {
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": FIELD_MASK,
            "Content-Type": "application/json",
        }
        seconds = self.timeout if timeout is None else min(timeout, self.timeout)
        # `TRANSPORT` is read at each call, so the tests' guard holds for every client.
        post = self._post if self._post is not None else TRANSPORT
        raw = post(ROUTES_URL, headers, json.dumps(body).encode(), seconds)
        return parse_answer(raw, allowed_modes=allowed_modes)
