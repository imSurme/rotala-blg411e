"""The Google Routes client for transit suggestions (FR-69, R17 #177).

Every test passes a fake `post`, so no test ever calls Google; the key in these tests is made up.
"""

import http.client
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from typing import Any

import pytest

from app.route_engine.distance import Coordinate
from app.transit.client import (
    FIELD_MASK,
    ROUTES_URL,
    GoogleRoutesClient,
    TransitLimitError,
    TransitUnavailableError,
    urllib_post,
)

FAKE_KEY = "test-key-not-real"
HAGIA_SOPHIA = Coordinate(lat=41.00862, lon=28.97802)
GALATA_TOWER = Coordinate(lat=41.02567, lon=28.97412)
DEPARTURE = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)

T1_STEP: dict[str, Any] = {
    "travelMode": "TRANSIT",
    "staticDuration": "660s",
    "polyline": {"encodedPolyline": "{nhyFswzoDqiBjW"},
    "transitDetails": {
        "stopDetails": {
            "departureStop": {"name": "Gülhane"},
            "arrivalStop": {"name": "Karaköy"},
        },
        "transitLine": {
            "name": "Kabataş - Bağcılar",
            "nameShort": "T1",
            "color": "#1f5faa",
            "vehicle": {"type": "TRAM"},
        },
        "stopCount": 3,
    },
}


def answer(*steps: dict[str, Any], duration: str = "1536s", meters: int = 3105) -> bytes:
    route = {"distanceMeters": meters, "duration": duration, "legs": [{"steps": list(steps)}]}
    return json.dumps({"routes": [route]}).encode()


def walk(seconds: int) -> dict[str, Any]:
    return {"travelMode": "WALK", "staticDuration": f"{seconds}s"}


class FakePost:
    """Records each request and answers with `body`, or raises `error`."""

    def __init__(self, body: bytes = b"{}", error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.requests: list[dict[str, Any]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        self.requests.append(
            {"url": url, "headers": headers, "body": json.loads(body), "timeout": timeout}
        )
        if self.error is not None:
            raise self.error
        return self.body


def client(post: FakePost, timeout: float = 5.0) -> GoogleRoutesClient:
    return GoogleRoutesClient(FAKE_KEY, timeout=timeout, post=post)


def test_asks_for_a_transit_route_in_turkish_at_the_departure_time() -> None:
    post = FakePost(answer(walk(300), T1_STEP, walk(126)))
    client(post, timeout=4.0).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    [request] = post.requests
    assert (
        request["url"]
        == ROUTES_URL
        == ("https://routes.googleapis.com/directions/v2:computeRoutes")
    )
    assert request["timeout"] == 4.0
    assert request["body"] == {
        "origin": {"location": {"latLng": {"latitude": 41.00862, "longitude": 28.97802}}},
        "destination": {"location": {"latLng": {"latitude": 41.02567, "longitude": 28.97412}}},
        "travelMode": "TRANSIT",
        "departureTime": "2026-12-26T08:00:00Z",
        # Stop names as on the signs (Gülhane, Karaköy), not translated.
        "languageCode": "tr",
        "computeAlternativeRoutes": False,
    }


def test_the_key_goes_in_a_header_never_in_the_url() -> None:
    post = FakePost(answer(T1_STEP))
    client(post).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    [request] = post.requests
    assert request["headers"]["X-Goog-Api-Key"] == FAKE_KEY
    assert FAKE_KEY not in request["url"]
    assert FAKE_KEY not in repr(client(post))


def test_asks_only_for_the_fields_it_shows() -> None:
    # A field mask with only these fields keeps the request in the Essentials SKU.
    post = FakePost(answer(T1_STEP))
    client(post).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    [request] = post.requests
    assert request["headers"]["X-Goog-FieldMask"] == FIELD_MASK
    assert set(FIELD_MASK.split(",")) == {
        "routes.duration",
        "routes.distanceMeters",
        "routes.legs.steps.travelMode",
        "routes.legs.steps.staticDuration",
        "routes.legs.steps.polyline.encodedPolyline",
        "routes.legs.steps.transitDetails.transitLine.nameShort",
        "routes.legs.steps.transitDetails.transitLine.name",
        "routes.legs.steps.transitDetails.transitLine.vehicle.type",
        "routes.legs.steps.transitDetails.transitLine.color",
        "routes.legs.steps.transitDetails.stopDetails.departureStop.name",
        "routes.legs.steps.transitDetails.stopDetails.arrivalStop.name",
        "routes.legs.steps.transitDetails.stopCount",
    }


def test_reads_the_lines_stops_and_minutes() -> None:
    post = FakePost(answer(walk(300), walk(120), T1_STEP, walk(126)))
    suggestion = client(post).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert suggestion.minutes == 26  # 1536 s
    assert suggestion.walking_minutes == 9  # 546 s
    assert suggestion.distance_meters == 3105
    [line] = suggestion.lines
    assert line.name == "T1"
    assert line.vehicle == "TRAM"
    assert line.color == "#1f5faa"
    assert line.from_stop == "Gülhane"
    assert line.to_stop == "Karaköy"
    assert line.stop_count == 3
    assert line.minutes == 11
    assert line.path == [(41.00862, 28.97802), (41.02567, 28.97412)]


def test_a_line_without_a_short_name_uses_its_name() -> None:
    step = json.loads(json.dumps(T1_STEP))
    del step["transitDetails"]["transitLine"]["nameShort"]
    step["transitDetails"]["transitLine"]["name"] = "Marmaray"
    step["transitDetails"]["transitLine"]["vehicle"]["type"] = "HEAVY_RAIL"
    suggestion = client(FakePost(answer(step))).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert [(line.name, line.vehicle) for line in suggestion.lines] == [("Marmaray", "HEAVY_RAIL")]


def test_missing_line_details_are_left_empty() -> None:
    step = {"travelMode": "TRANSIT", "staticDuration": "300s", "transitDetails": {}}
    suggestion = client(FakePost(answer(step))).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    [line] = suggestion.lines
    assert line.name is None
    assert line.vehicle is None
    assert line.color is None
    assert line.from_stop is None
    assert line.to_stop is None
    assert line.stop_count is None
    assert line.path == []


@pytest.mark.parametrize("color", ["red", "#12345", "#1f5faa;background:url(x)", 7])
def test_a_color_that_is_not_hex_is_dropped(color: object) -> None:
    # The page puts the color into the map's style; only #rrggbb gets there.
    step = json.loads(json.dumps(T1_STEP))
    step["transitDetails"]["transitLine"]["color"] = color
    suggestion = client(FakePost(answer(step))).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert suggestion.lines[0].color is None


def test_a_route_without_a_transit_step_has_no_lines() -> None:
    # Google answers a transit request with a walk when walking is best.
    suggestion = client(FakePost(answer(walk(900), duration="900s"))).transit(
        HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE
    )

    assert suggestion is not None
    assert suggestion.lines == []
    assert suggestion.walking_minutes == 15


@pytest.mark.parametrize("body", [b"{}", b'{"routes": []}'])
def test_no_route_is_none(body: bytes) -> None:
    assert client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE) is None


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b'{"routes": "x"}',
        b'{"routes": [{"legs": []}]}',  # no duration
        b'{"routes": [{"duration": "soon", "legs": []}]}',
        b'{"routes": [{"duration": "60s", "legs": "x"}]}',
    ],
)
def test_an_answer_it_cannot_read_is_unavailable(body: bytes) -> None:
    with pytest.raises(TransitUnavailableError):
        client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)


def test_a_failed_request_is_unavailable() -> None:
    post = FakePost(error=TransitUnavailableError("HTTP 403"))
    with pytest.raises(TransitUnavailableError, match="HTTP 403"):
        client(post).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)


def test_departure_needs_a_time_zone() -> None:
    with pytest.raises(ValueError, match="time zone"):
        client(FakePost(answer(T1_STEP))).transit(
            HAGIA_SOPHIA, GALATA_TOWER, datetime(2026, 12, 26, 8, 0)
        )


def test_the_client_needs_a_key() -> None:
    with pytest.raises(ValueError, match="key"):
        GoogleRoutesClient("  ")


class _Response:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def test_urllib_post_sends_the_request_and_returns_the_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def urlopen(request: Any, timeout: float) -> _Response:
        seen.update(
            url=request.full_url, method=request.get_method(), data=request.data, timeout=timeout
        )
        return _Response(b'{"routes": []}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    body = urllib_post(ROUTES_URL, {"X-Goog-Api-Key": FAKE_KEY}, b"{}", 3.0)

    assert body == b'{"routes": []}'
    assert seen == {"url": ROUTES_URL, "method": "POST", "data": b"{}", "timeout": 3.0}


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (urllib.error.HTTPError(ROUTES_URL, 403, "Forbidden", Message(), None), "HTTP 403"),
        (TimeoutError(), "timeout"),
        (urllib.error.URLError("no route to host"), "network error"),
        (http.client.IncompleteRead(b""), "network error"),
    ],
)
def test_urllib_post_turns_failures_into_short_reasons(
    monkeypatch: pytest.MonkeyPatch, error: Exception, reason: str
) -> None:
    def urlopen(request: Any, timeout: float) -> _Response:
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(TransitUnavailableError) as raised:
        urllib_post(ROUTES_URL, {}, b"{}", 3.0)
    # A short reason only: never the URL's answer, which could echo the key.
    assert str(raised.value) == reason


def test_googles_limit_is_its_own_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # 429: the project's quota or rate limit; the leg says "limit reached" (R17, #177).
    def urlopen(request: Any, timeout: float) -> _Response:
        raise urllib.error.HTTPError(ROUTES_URL, 429, "Too Many Requests", Message(), None)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(TransitLimitError, match="HTTP 429"):
        urllib_post(ROUTES_URL, {}, b"{}", 3.0)


def test_another_http_error_is_not_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    def urlopen(request: Any, timeout: float) -> _Response:
        raise urllib.error.HTTPError(ROUTES_URL, 403, "Forbidden", Message(), None)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(TransitUnavailableError) as raised:
        urllib_post(ROUTES_URL, {}, b"{}", 3.0)
    assert not isinstance(raised.value, TransitLimitError)


# --- The walks to and from the stops (the map joins the places to the rides) ---------------------


def encode(points: list[tuple[float, float]]) -> str:
    """Google's encoded polyline of `points` (5 decimals), for the answers of these tests."""
    out: list[str] = []
    last = (0, 0)
    for lat, lon in points:
        here = (round(lat * 1e5), round(lon * 1e5))
        for delta in (here[0] - last[0], here[1] - last[1]):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        last = here
    return "".join(out)


def walk_on(seconds: int, *points: tuple[float, float]) -> dict[str, Any]:
    return {**walk(seconds), "polyline": {"encodedPolyline": encode(list(points))}}


def test_the_walks_to_and_from_the_stops_are_kept_for_the_map() -> None:
    # Two walking steps to the stop make one walk; the walk after the ride is its own.
    body = answer(
        walk_on(120, (41.00862, 28.97802), (41.0095, 28.9790)),
        walk_on(60, (41.0095, 28.9790), (41.00862, 28.97802)),
        T1_STEP,
        walk_on(300, (41.02567, 28.97412), (41.0260, 28.9745)),
    )

    suggestion = client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert suggestion.walks == [
        [(41.00862, 28.97802), (41.0095, 28.979), (41.00862, 28.97802)],
        [(41.02567, 28.97412), (41.026, 28.9745)],
    ]


def test_a_walk_without_a_path_is_left_out() -> None:
    body = answer(walk(120), T1_STEP, walk(60))

    suggestion = client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert suggestion.walks == []
    assert suggestion.walking_minutes == 3
