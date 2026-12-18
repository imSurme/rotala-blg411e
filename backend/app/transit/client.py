"""Google Routes API client for transit suggestions (FR-69, R17 #177).

One `computeRoutes` request with `travelMode: TRANSIT` per leg, with a field mask of only the
fields the page shows (that keeps the request in the Essentials SKU: check the SKU before adding
a field). The key goes in a header, never in the URL or a log, and a redirect is refused, so the
header never goes to another host. The answer is not trusted: at most `MAX_ANSWER_BYTES`, at most
`MAX_STEPS` steps, durations, names and polylines checked (`polyline.py`); anything else makes the
leg unavailable. `post` is the HTTP call; tests pass a fake, so no test ever calls Google.
"""

import http.client
import json
import math
import re
import urllib.error
import urllib.request
from collections.abc import Callable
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
    ) -> TransitSuggestion | None: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect: urllib would follow it with the same headers, the key included."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    """POST with the standard library (no new dependency); failures become short reasons. A
    redirect is an error (`HTTP 3xx`), and an answer above `MAX_ANSWER_BYTES` is not read."""
    # The URL is always ROUTES_URL (https).
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read(MAX_ANSWER_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise TransitLimitError("HTTP 429") from None
        raise TransitUnavailableError(f"HTTP {error.code}") from None
    except TimeoutError:
        raise TransitUnavailableError("timeout") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        raise TransitUnavailableError("network error") from None
    if len(raw) > MAX_ANSWER_BYTES:
        raise TransitUnavailableError("answer too large")
    return raw


def _seconds(value: object) -> float:
    match = _DURATION.match(value) if isinstance(value, str) else None
    if match is None or float(match.group(1)) > MAX_SECONDS:
        raise TransitUnavailableError("unreadable duration")
    return float(match.group(1))


def _minutes(seconds: float) -> int:
    return math.floor(seconds / 60 + 0.5)


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _object(value: object) -> dict[str, Any]:
    """A part of the answer that must be an object."""
    if not isinstance(value, dict):
        raise TransitUnavailableError("unexpected answer")
    return value


def _count(value: object) -> int | None:
    # bool is an int in Python, but true is no count.
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _text(value: object) -> str | None:
    return value.strip()[:MAX_NAME_CHARS] or None if isinstance(value, str) else None


def _path(step: dict[str, Any]) -> list[tuple[float, float]]:
    encoded = _dict(step.get("polyline")).get("encodedPolyline")
    if not isinstance(encoded, str):
        return []
    try:
        return decode_polyline(encoded)
    except ValueError:
        raise TransitUnavailableError("unreadable polyline") from None


def _line(step: dict[str, Any], seconds: float) -> TransitLine:
    details = _dict(step.get("transitDetails"))
    line = _dict(details.get("transitLine"))
    stops = _dict(details.get("stopDetails"))
    color = line.get("color")
    return TransitLine(
        name=_text(line.get("nameShort")) or _text(line.get("name")),
        vehicle=_text(_dict(line.get("vehicle")).get("type")),
        color=color if isinstance(color, str) and _COLOR.match(color) else None,
        from_stop=_text(_dict(stops.get("departureStop")).get("name")),
        to_stop=_text(_dict(stops.get("arrivalStop")).get("name")),
        stop_count=_count(details.get("stopCount")),
        minutes=_minutes(seconds),
        path=_path(step),
    )


def parse_answer(raw: bytes) -> TransitSuggestion | None:
    """The first route of Google's answer; None when Google found no route.

    Raises TransitUnavailableError for an answer it cannot read or trust.
    """
    if len(raw) > MAX_ANSWER_BYTES:
        raise TransitUnavailableError("answer too large")
    try:
        answer = json.loads(raw)
    except (ValueError, RecursionError):
        raise TransitUnavailableError("not JSON") from None
    try:
        return _suggestion(answer)
    except ValueError:  # a model's check, e.g. a value Pydantic refuses
        raise TransitUnavailableError("unexpected answer") from None


def _suggestion(answer: object) -> TransitSuggestion | None:
    if not isinstance(answer, dict):
        raise TransitUnavailableError("unexpected answer")
    routes = answer.get("routes", [])
    if not isinstance(routes, list):
        raise TransitUnavailableError("unexpected answer")
    if not routes:
        return None
    route = _object(routes[0])
    total = _seconds(route.get("duration"))
    legs = route.get("legs", [])
    if not isinstance(legs, list):
        raise TransitUnavailableError("unexpected answer")
    walking = 0.0
    lines: list[TransitLine] = []
    # Walking steps next to each other make one walk; a ride ends it.
    walks: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    steps_read = 0
    for leg in legs:
        steps = _object(leg).get("steps", [])
        for step in steps if isinstance(steps, list) else []:
            steps_read += 1
            if steps_read > MAX_STEPS:
                raise TransitUnavailableError("too many steps")
            step = _object(step)
            seconds = _seconds(step.get("staticDuration", "0s"))
            if step.get("travelMode") == "TRANSIT":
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
        self, api_key: str, *, timeout: float = TIMEOUT_SECONDS, post: PostJson = urllib_post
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
    ) -> TransitSuggestion | None:
        """The transit route at `departure`, None when there is none; `timeout` shortens the
        client's own (the time the caller's deadline leaves).

        Raises TransitUnavailableError when the request fails or the answer cannot be read.
        """
        if departure.tzinfo is None:
            raise ValueError("the departure needs a time zone")
        body = {
            "origin": _location(origin),
            "destination": _location(destination),
            "travelMode": "TRANSIT",
            "departureTime": departure.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "languageCode": LANGUAGE,
            "computeAlternativeRoutes": False,
        }
        headers = {
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": FIELD_MASK,
            "Content-Type": "application/json",
        }
        seconds = self.timeout if timeout is None else min(timeout, self.timeout)
        raw = self._post(ROUTES_URL, headers, json.dumps(body).encode(), seconds)
        return parse_answer(raw)
