"""The shape of a way along the streets, from the OpenRouteService Directions API (FR-80, EI-03).

The travel times come from the Matrix API (`distance.py`), which has no shapes. This client uses
the same key, address and HTTP call, but the free plan counts Directions requests apart (2,000 per
day and 40 per minute; Matrix 500 and 40, account.heigit.org/info/plans, 24 Dec 2026). So a
failure here never pauses the travel times (`OrsCooldown` in `distance.py` is not shared).

The ORS API key is sent only in the `Authorization` header and is never logged.
"""

import json
from collections.abc import Sequence
from itertools import pairwise

from app.core.config import Settings
from app.route_engine.distance import (
    ORS_PROFILES,
    ORS_TIMEOUT_SECONDS,
    Coordinate,
    Mode,
    OrsUnavailableError,
    PostJson,
    urllib_post,
)
from app.transit.polyline import decode_polyline

Shape = list[tuple[float, float]]  # [lat, lon] points
# How far from a place a street may be. ORS stops at 350 m, but Topkapı Palace is 356 m from the
# nearest street for cars, and the Matrix API gives a driving time there (tried on 24 Dec 2026).
SEARCH_RADIUS_METERS = 1000


class DirectionsClient:
    """OpenRouteService Directions API. Implements FR-80 (CR-20).

    `post` is the HTTP call; tests pass a fake, so CI never calls the real ORS (R-08).
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.heigit.org/openrouteservice",
        timeout: float = ORS_TIMEOUT_SECONDS,
        post: PostJson = urllib_post,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("the ORS base URL must start with https://")
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._post = post

    def __repr__(self) -> str:
        return f"DirectionsClient(base_url={self.base_url!r})"

    def shapes(self, points: Sequence[Coordinate], mode: Mode, *, timeout: float) -> list[Shape]:
        """The way between each two consecutive points, in one request.

        ORS starts and ends on the nearest street, so a shape does not touch the points exactly.
        Raises OrsUnavailableError when ORS fails, refuses the request or answers nonsense.
        """
        body = {
            "coordinates": [[p.lon, p.lat] for p in points],  # ORS: [lon, lat]
            "instructions": False,
            "radiuses": [SEARCH_RADIUS_METERS] * len(points),
        }
        headers = {
            "Authorization": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        url = f"{self.base_url}/v2/directions/{ORS_PROFILES[mode]}/json"
        return _parse(self._post(url, headers, json.dumps(body).encode(), timeout), len(points))


def _parse(raw: bytes, n_points: int) -> list[Shape]:
    """One shape per leg: `way_points` holds the index of each asked point in the geometry."""
    try:
        route = json.loads(raw)["routes"][0]
        ends = route["way_points"]
        geometry = route["geometry"]
        if not isinstance(geometry, str) or not isinstance(ends, list):
            raise TypeError
        # Repeated points stay, or the indexes would no longer fit.
        points = decode_polyline(geometry, keep_repeated=True)
    except (ValueError, TypeError, KeyError, IndexError):
        raise OrsUnavailableError("unexpected answer", transient=False) from None
    if (
        len(ends) != n_points
        or not all(type(end) is int for end in ends)
        or ends[0] != 0
        or ends[-1] != len(points) - 1
        or any(a > b for a, b in pairwise(ends))
    ):
        raise OrsUnavailableError("unexpected answer", transient=False)
    return [_without_repeats(points[a : b + 1]) for a, b in pairwise(ends)]


def _without_repeats(points: Shape) -> Shape:
    return [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]


def directions_client_from_settings(settings: Settings) -> DirectionsClient | None:
    """The client, or None without `ORS_API_KEY` (then the map keeps its straight lines)."""
    if settings.ors_api_key is None:
        return None
    return DirectionsClient(
        api_key=settings.ors_api_key.get_secret_value(),
        base_url=settings.ors_base_url,
        timeout=settings.ors_timeout_seconds,
    )
