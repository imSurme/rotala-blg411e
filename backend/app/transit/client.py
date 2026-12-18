"""Google Routes API client for transit suggestions (FR-69, R17 #177).

One `computeRoutes` request with `travelMode: TRANSIT` per leg, with a field mask of only the
fields the page shows (that keeps the request in the Essentials SKU: check the SKU before adding
a field). The key goes in a header, never in the URL or a log. `post` is the HTTP call; tests pass
a fake, so no test ever calls Google.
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
        self, origin: Coordinate, destination: Coordinate, departure: datetime
    ) -> TransitSuggestion | None: ...


def urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    """POST with the standard library (no new dependency); failures become short reasons."""
    # The URL is always ROUTES_URL (https).
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise TransitLimitError("HTTP 429") from None
        raise TransitUnavailableError(f"HTTP {error.code}") from None
    except TimeoutError:
        raise TransitUnavailableError("timeout") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        raise TransitUnavailableError("network error") from None


def _seconds(value: object) -> float:
    match = _DURATION.match(value) if isinstance(value, str) else None
    if match is None:
        raise TransitUnavailableError("unreadable duration")
    return float(match.group(1))


def _minutes(seconds: float) -> int:
    return math.floor(seconds / 60 + 0.5)


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _line(step: dict[str, Any], seconds: float) -> TransitLine:
    details = _dict(step.get("transitDetails"))
    line = _dict(details.get("transitLine"))
    stops = _dict(details.get("stopDetails"))
    color = line.get("color")
    stop_count = details.get("stopCount")
    encoded = _dict(step.get("polyline")).get("encodedPolyline")
    return TransitLine(
        name=_text(line.get("nameShort")) or _text(line.get("name")),
        vehicle=_text(_dict(line.get("vehicle")).get("type")),
        color=color if isinstance(color, str) and _COLOR.match(color) else None,
        from_stop=_text(_dict(stops.get("departureStop")).get("name")),
        to_stop=_text(_dict(stops.get("arrivalStop")).get("name")),
        stop_count=stop_count if isinstance(stop_count, int) and stop_count >= 0 else None,
        minutes=_minutes(seconds),
        path=decode_polyline(encoded) if isinstance(encoded, str) else [],
    )


def parse_answer(raw: bytes) -> TransitSuggestion | None:
    """The first route of Google's answer; None when Google found no route."""
    try:
        answer = json.loads(raw)
    except ValueError:
        raise TransitUnavailableError("not JSON") from None
    if not isinstance(answer, dict):
        raise TransitUnavailableError("unexpected answer")
    routes = answer.get("routes", [])
    if not isinstance(routes, list):
        raise TransitUnavailableError("unexpected answer")
    if not routes:
        return None
    route = _dict(routes[0])
    total = _seconds(route.get("duration"))
    legs = route.get("legs", [])
    if not isinstance(legs, list):
        raise TransitUnavailableError("unexpected answer")
    walking = 0.0
    lines: list[TransitLine] = []
    # Walking steps next to each other make one walk; a ride ends it.
    walks: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    for leg in legs:
        steps = _dict(leg).get("steps", [])
        for step in steps if isinstance(steps, list) else []:
            step = _dict(step)
            seconds = _seconds(step.get("staticDuration", "0s"))
            if step.get("travelMode") == "TRANSIT":
                lines.append(_line(step, seconds))
                if current:
                    walks.append(current)
                current = []
                continue
            walking += seconds
            encoded = _dict(step.get("polyline")).get("encodedPolyline")
            for point in decode_polyline(encoded) if isinstance(encoded, str) else []:
                if not current or current[-1] != point:
                    current.append(point)
    if current:
        walks.append(current)
    meters = route.get("distanceMeters")
    return TransitSuggestion(
        minutes=_minutes(total),
        walking_minutes=_minutes(walking),
        distance_meters=meters if isinstance(meters, int) and meters >= 0 else None,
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
        self, origin: Coordinate, destination: Coordinate, departure: datetime
    ) -> TransitSuggestion | None:
        """The transit route at `departure`, None when there is none.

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
        raw = self._post(ROUTES_URL, headers, json.dumps(body).encode(), self.timeout)
        return parse_answer(raw)
