"""The Google Routes client for transit suggestions (FR-69, R17 #177).

Every test passes a fake `post`, so no test ever calls Google; the key in these tests is made up.
"""

import json
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.route_engine.distance import Coordinate
from app.transit.client import (
    FIELD_MASK,
    ROUTES_URL,
    GoogleRoutesClient,
    TransitLimitError,
    TransitUnavailableError,
    https_post,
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


@pytest.mark.parametrize("color", ["red", "#12345", "#1f5faa;background:url(x)"])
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


# --- Redirects and answer size (#219 review, Celil 5 and 9) ------------------------------------


class _Server:
    """A local HTTP server on 127.0.0.1 that answers every request with `reply`, and records the
    requests it gets (method, path, headers). Never Google: only this machine."""

    def __init__(self, reply: Callable[[BaseHTTPRequestHandler], None]) -> None:
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _any(self) -> None:
                server.requests.append((self.command, self.path, dict(self.headers.items())))
                # Read the request's body first: answering with it unread can end the
                # connection with a reset on Windows, which the client reads as a network error.
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                reply(self)

            do_GET = do_POST = _any  # noqa: N815 - the names http.server calls

            def log_message(self, *_: object) -> None:
                return None

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_Server":
        self.thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _ok(handler: BaseHTTPRequestHandler) -> None:
    body = b'{"routes": []}'
    handler.send_response(200)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_is_refused_and_the_key_never_goes_to_another_host(code: int) -> None:
    with _Server(_ok) as elsewhere:

        def redirect(handler: BaseHTTPRequestHandler) -> None:
            handler.send_response(code)
            handler.send_header("Location", elsewhere.url)
            handler.send_header("Content-Length", "0")
            handler.end_headers()

        with _Server(redirect) as first, pytest.raises(TransitUnavailableError) as raised:
            https_post(first.url, {"X-Goog-Api-Key": FAKE_KEY}, b"{}", 3.0)

    assert str(raised.value) == f"HTTP {code}"
    assert elsewhere.requests == []


def _reply(status: int, body: bytes = b"") -> Callable[[BaseHTTPRequestHandler], None]:
    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    return reply


def test_https_post_sends_the_request_and_returns_the_body() -> None:
    with _Server(_ok) as server:
        body = https_post(server.url + "v2?x=1", {"X-Goog-Api-Key": FAKE_KEY}, b"{}", 3.0)

    assert body == b'{"routes": []}'
    [(method, path, headers)] = server.requests
    assert (method, path, headers["X-Goog-Api-Key"]) == ("POST", "/v2?x=1", FAKE_KEY)


def test_googles_limit_is_its_own_error() -> None:
    # 429: the project's quota or rate limit; the leg says "limit reached" (R17, #177).
    with _Server(_reply(429)) as server, pytest.raises(TransitLimitError, match="HTTP 429"):
        https_post(server.url, {}, b"{}", 3.0)


def test_another_http_error_is_a_short_reason_not_the_limit() -> None:
    reply = _reply(403, b"the answer could echo the key")
    with _Server(reply) as server, pytest.raises(TransitUnavailableError) as raised:
        https_post(server.url, {}, b"{}", 3.0)
    # A short reason only: never the answer, which could echo the key.
    assert str(raised.value) == "HTTP 403"
    assert not isinstance(raised.value, TransitLimitError)


def test_no_server_is_a_network_error() -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with pytest.raises(TransitUnavailableError) as raised:
        https_post(f"http://127.0.0.1:{port}/", {}, b"{}", 3.0)
    assert str(raised.value) == "network error"


def test_an_answer_cut_short_is_a_network_error() -> None:
    def cut(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "1000")
        handler.end_headers()
        handler.wfile.write(b'{"routes"')
        handler.close_connection = True

    with _Server(cut) as server, pytest.raises(TransitUnavailableError) as raised:
        https_post(server.url, {}, b"{}", 3.0)
    assert str(raised.value) == "network error"


@pytest.mark.parametrize(
    "url", ["http://routes.googleapis.com/x", "ftp://127.0.0.1/", "file:///etc/passwd"]
)
def test_only_https_goes_out(url: str) -> None:
    # Plain HTTP only to this machine (the tests' servers); nothing is opened for the others.
    with pytest.raises(TransitUnavailableError, match="not an HTTPS address"):
        https_post(url, {}, b"{}", 3.0)


def _trickle(handler: BaseHTTPRequestHandler) -> None:
    # One byte every 0.2 s: each read is quick, so only a deadline on the whole call stops it.
    handler.send_response(200)
    handler.send_header("Content-Length", "100000")
    handler.end_headers()
    try:
        for _ in range(100):
            handler.wfile.write(b" ")
            handler.wfile.flush()
            time.sleep(0.2)
    except OSError:
        pass


def _slow_headers(handler: BaseHTTPRequestHandler) -> None:
    handler.wfile.write(b"HTTP/1.1 200 OK\r\n")
    try:
        for n in range(100):
            handler.wfile.write(f"X-{n}: a\r\n".encode())
            handler.wfile.flush()
            time.sleep(0.2)
    except OSError:
        pass


@pytest.mark.parametrize("reply", [_trickle, _slow_headers], ids=["slow body", "slow headers"])
def test_a_slow_trickle_is_cut_off_at_the_timeout(
    reply: Callable[[BaseHTTPRequestHandler], None],
) -> None:
    # Celil's slow-drip probe outlived the socket timeout (#219 re-review).
    with _Server(reply) as server:
        started = time.monotonic()
        with pytest.raises(TransitUnavailableError) as raised:
            https_post(server.url, {}, b"{}", 1.0)
        elapsed = time.monotonic() - started

    assert str(raised.value) == "timeout"
    assert elapsed < 2.0


def test_an_answer_larger_than_the_limit_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.transit.client.MAX_ANSWER_BYTES", 1000)

    def big(handler: BaseHTTPRequestHandler) -> None:
        body = b'{"routes": [], "x": "' + b"a" * 5000 + b'"}'
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    with _Server(big) as server, pytest.raises(TransitUnavailableError) as raised:
        https_post(server.url, {}, b"{}", 3.0)

    assert str(raised.value) == "answer too large"


# --- Answers that cannot be trusted (#219 review, Celil 9) ------------------------------------


def _route_with(steps: Any = None, *, legs: Any = None) -> bytes:
    route = {"duration": "600s", "legs": legs if legs is not None else [{"steps": steps}]}
    return json.dumps({"routes": [route]}).encode()


def _transit_on(encoded: str) -> dict[str, Any]:
    return {**T1_STEP, "polyline": {"encodedPolyline": encoded}}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(_route_with(["a step that is not an object"]), id="step not an object"),
        pytest.param(_route_with(legs=["a leg that is not an object"]), id="leg not an object"),
        pytest.param(_route_with([walk(10)] * 301), id="too many steps"),
        pytest.param(_route_with([_transit_on("{nhyF swzoD")]), id="polyline with a space"),
        pytest.param(_route_with([_transit_on("{nhyF\x00swzoD")]), id="polyline with a NUL"),
        # 91 degrees north is outside the earth.
        pytest.param(_route_with([_transit_on(encode([(91.0, 28.9)]))]), id="latitude above 90"),
        pytest.param(
            _route_with([_transit_on(encode([(41.0, 28.9), (41.0, 190.0)]))]),
            id="longitude above 180",
        ),
        pytest.param(_route_with([_transit_on("?" * 50_001)]), id="polyline too long"),
        pytest.param(_route_with([{**walk(0), "staticDuration": "999999999s"}]), id="duration"),
        pytest.param(
            json.dumps({"routes": [{"duration": "1e400s", "legs": []}]}).encode(), id="huge"
        ),
        pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deeply nested"),
    ],
)
def test_an_answer_it_cannot_trust_is_unavailable(body: bytes) -> None:
    with pytest.raises(TransitUnavailableError):
        client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)


def _with(path: tuple[str, ...], value: Any) -> bytes:
    """`answer(T1_STEP)` with the field at `path` (keys under the transit step) set to `value`."""
    step = json.loads(json.dumps(T1_STEP))
    target = step
    for name in path[:-1]:
        target = target[name]
    target[path[-1]] = value
    return answer(step)


@pytest.mark.parametrize(
    "body",
    [
        # An error body with HTTP 200 is not "no transit" (#219 re-review, Celil).
        pytest.param(b'{"error": {"code": 400, "message": "bad"}}', id="error body"),
        pytest.param(b'{"routes": [], "error": {"code": 400}}', id="routes and an error"),
        pytest.param(b'{"routes": null, "status": "x"}', id="another field"),
        pytest.param(_with(("transitDetails", "stopCount"), True), id="count true"),
        pytest.param(_with(("transitDetails", "stopCount"), "3"), id="count as text"),
        pytest.param(_with(("transitDetails", "stopCount"), -1), id="negative count"),
        pytest.param(_with(("transitDetails", "transitLine", "color"), 7), id="color a number"),
        pytest.param(_with(("transitDetails", "transitLine", "nameShort"), ["T1"]), id="name list"),
        pytest.param(_with(("transitDetails", "transitLine"), "T1"), id="line not an object"),
        pytest.param(_with(("transitDetails", "transitLine", "vehicle"), "TRAM"), id="vehicle"),
        pytest.param(_with(("transitDetails",), []), id="details not an object"),
        pytest.param(_with(("transitDetails", "stopDetails", "departureStop"), "x"), id="stop"),
        pytest.param(_with(("polyline",), "abc"), id="polyline not an object"),
        pytest.param(_with(("polyline", "encodedPolyline"), 5), id="encoded not text"),
        pytest.param(_with(("travelMode",), 1), id="mode not text"),
        pytest.param(_route_with("not a list"), id="steps not a list"),
        pytest.param(
            json.dumps({"routes": [{"duration": "60s", "distanceMeters": True}]}).encode(),
            id="distance true",
        ),
    ],
)
def test_an_answer_with_a_field_of_the_wrong_type_is_unavailable(body: bytes) -> None:
    with pytest.raises(TransitUnavailableError):
        client(FakePost(body)).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)


def test_a_very_long_name_is_cut() -> None:
    step = json.loads(json.dumps(T1_STEP))
    step["transitDetails"]["stopDetails"]["departureStop"]["name"] = "G" * 5000

    suggestion = client(FakePost(answer(step))).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE)

    assert suggestion is not None
    assert suggestion.lines[0].from_stop == "G" * 100


def test_a_caller_can_shorten_the_timeout_but_not_lengthen_it() -> None:
    post = FakePost(answer(T1_STEP))
    client(post, timeout=5.0).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE, timeout=1.5)
    client(post, timeout=5.0).transit(HAGIA_SOPHIA, GALATA_TOWER, DEPARTURE, timeout=30.0)

    assert [request["timeout"] for request in post.requests] == [1.5, 5.0]
