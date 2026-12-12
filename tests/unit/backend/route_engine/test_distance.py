"""WBS-5.1: straight-line estimates and the OpenRouteService matrix client (no database).

ORS is never called for real (R-08): every test gives the client a fake HTTP function.
"""

import json
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.route_engine.distance import (
    BR_11_STRAIGHT_LINE,
    Coordinate,
    OrsClient,
    OrsUnavailableError,
    StraightLine,
    TravelEstimate,
    haversine_meters,
    ors_client_from_settings,
    straight_line_estimate,
    straight_line_from_settings,
)

API_KEY = "test-key-not-real-123"
SULTANAHMET = Coordinate(lat=41.0054, lon=28.9768)
TAKSIM = Coordinate(lat=41.0370, lon=28.9850)
GALATA = Coordinate(lat=41.0256, lon=28.9744)


@dataclass
class FakeOrs:
    """Stands in for the HTTP call; answers like ORS with durations made from the coordinates."""

    fail_with: OrsUnavailableError | None = None
    response: Callable[[dict[str, Any]], Any] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        payload = json.loads(body)
        self.calls.append({"url": url, "headers": headers, "payload": payload, "timeout": timeout})
        if self.fail_with is not None:
            raise self.fail_with
        if self.response is not None:
            return json.dumps(self.response(payload)).encode()
        locations = payload["locations"]
        sources = payload.get("sources", range(len(locations)))
        destinations = payload.get("destinations", range(len(locations)))
        return json.dumps(
            {
                "durations": [
                    [_fake_seconds(locations[s], locations[d]) for d in destinations]
                    for s in sources
                ],
                "distances": [
                    [_fake_seconds(locations[s], locations[d]) * 10 for d in destinations]
                    for s in sources
                ],
            }
        ).encode()


def _fake_seconds(a: list[float], b: list[float]) -> float:
    """A deterministic duration from the coordinates, so tests can tell pairs apart."""
    return round(abs(a[0] - b[0]) * 10_000 + abs(a[1] - b[1]) * 10_000, 1)


def client(fake: FakeOrs, **kwargs: Any) -> OrsClient:
    return OrsClient(api_key=API_KEY, post=fake, **kwargs)


# --- Haversine and the straight-line estimate -------------------------------------------------


def test_one_degree_of_latitude_is_about_111_km() -> None:
    assert haversine_meters(Coordinate(41.0, 29.0), Coordinate(42.0, 29.0)) == pytest.approx(
        111_195, rel=1e-3
    )


def test_sultanahmet_to_taksim_matches_the_spherical_law_of_cosines() -> None:
    lat1, lon1, lat2, lon2 = map(
        math.radians, (SULTANAHMET.lat, SULTANAHMET.lon, TAKSIM.lat, TAKSIM.lon)
    )
    expected = 6_371_008.8 * math.acos(
        math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    )

    distance = haversine_meters(SULTANAHMET, TAKSIM)

    assert distance == pytest.approx(expected, rel=1e-6)
    assert 3_400 < distance < 3_700  # about 3.6 km as the crow flies


def test_haversine_is_symmetric_and_zero_for_the_same_point() -> None:
    assert haversine_meters(SULTANAHMET, TAKSIM) == pytest.approx(
        haversine_meters(TAKSIM, SULTANAHMET)
    )
    assert haversine_meters(GALATA, GALATA) == 0


@pytest.mark.parametrize(
    ("mode", "kmh"),
    [("walking", BR_11_STRAIGHT_LINE.walking_kmh), ("driving", BR_11_STRAIGHT_LINE.driving_kmh)],
)
def test_straight_line_estimate_uses_the_detour_factor_and_mode_speed(
    mode: str, kmh: float
) -> None:
    estimate = straight_line_estimate(SULTANAHMET, TAKSIM, mode)  # type: ignore[arg-type]

    meters = haversine_meters(SULTANAHMET, TAKSIM) * BR_11_STRAIGHT_LINE.detour
    assert estimate.source == "straight_line"
    assert estimate.estimated
    assert estimate.distance_meters == round(meters)
    assert estimate.duration_seconds == round(meters / (kmh * 1000 / 3600))


@pytest.fixture(autouse=True)
def no_straight_line_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """`Settings(_env_file=None)` still reads the shell; a set STRAIGHT_LINE_* must not leak in
    (review of #94)."""
    for name in ("STRAIGHT_LINE_DETOUR", "STRAIGHT_LINE_WALKING_KMH", "STRAIGHT_LINE_DRIVING_KMH"):
        monkeypatch.delenv(name, raising=False)


def test_the_straight_line_values_are_br_11s() -> None:
    """BR-11 (Q-22): the straight-line distance x 1.3, walking 5 km/h, driving 25 km/h."""
    assert StraightLine(detour=1.3, walking_kmh=5.0, driving_kmh=25.0) == BR_11_STRAIGHT_LINE
    assert straight_line_from_settings(Settings(_env_file=None)) == BR_11_STRAIGHT_LINE


def test_the_straight_line_values_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRAIGHT_LINE_DETOUR", "1.5")
    monkeypatch.setenv("STRAIGHT_LINE_WALKING_KMH", "4.5")
    monkeypatch.setenv("STRAIGHT_LINE_DRIVING_KMH", "20")

    assert straight_line_from_settings(Settings(_env_file=None)) == StraightLine(1.5, 4.5, 20.0)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STRAIGHT_LINE_DETOUR", "0.9"),  # streets are never shorter than the straight line
        ("STRAIGHT_LINE_WALKING_KMH", "0"),
        ("STRAIGHT_LINE_DRIVING_KMH", "0"),  # a division by zero (review of #94)
        ("STRAIGHT_LINE_DRIVING_KMH", "-25"),
        # an infinite or undefined value overflows or gives a leg of 0 minutes (review of #94)
        ("STRAIGHT_LINE_DETOUR", "inf"),
        ("STRAIGHT_LINE_WALKING_KMH", "inf"),
        ("STRAIGHT_LINE_DRIVING_KMH", "inf"),
        ("STRAIGHT_LINE_DETOUR", "nan"),
        ("STRAIGHT_LINE_WALKING_KMH", "nan"),
        ("STRAIGHT_LINE_DRIVING_KMH", "nan"),
    ],
)
def test_impossible_straight_line_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name.lower()):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "values",
    [
        {"detour": 0.9},
        {"detour": math.inf},
        {"walking_kmh": 0.0},
        {"walking_kmh": math.nan},
        {"driving_kmh": -25.0},
        {"driving_kmh": math.inf},
    ],
)
def test_impossible_straight_line_values_are_refused_also_when_built_directly(
    values: dict[str, float],
) -> None:
    """The same rules as the settings, so a direct `StraightLine` never divides by zero or
    overflows (review of #94)."""
    with pytest.raises(ValueError, match="StraightLine"):
        StraightLine(**values)


@pytest.mark.parametrize("mode", ["walking", "driving"])
def test_straight_line_estimate_uses_the_given_values(mode: str) -> None:
    values = StraightLine(detour=2.0, walking_kmh=4.0, driving_kmh=40.0)
    kmh = {"walking": 4.0, "driving": 40.0}[mode]

    estimate = straight_line_estimate(SULTANAHMET, TAKSIM, mode, values)  # type: ignore[arg-type]

    meters = haversine_meters(SULTANAHMET, TAKSIM) * 2.0
    assert estimate.distance_meters == round(meters)
    assert estimate.duration_seconds == round(meters / (kmh * 1000 / 3600))


def test_walking_estimate_sultanahmet_taksim_is_about_an_hour() -> None:
    estimate = straight_line_estimate(SULTANAHMET, TAKSIM, "walking")
    assert 50 <= estimate.minutes <= 62


@pytest.mark.parametrize(("seconds", "minutes"), [(0, 0), (1, 1), (60, 1), (61, 2), (599, 10)])
def test_minutes_round_up_so_a_timeline_is_never_too_tight(seconds: int, minutes: int) -> None:
    assert TravelEstimate(seconds, 0, "ors").minutes == minutes
    assert not TravelEstimate(seconds, 0, "ors").estimated


# --- ORS request ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "profile"), [("walking", "foot-walking"), ("driving", "driving-car")]
)
def test_matrix_request_uses_the_mode_profile_lon_lat_order_and_header_key(
    mode: str, profile: str
) -> None:
    fake = FakeOrs()

    client(fake).matrix([SULTANAHMET, TAKSIM], [0], [1], mode)  # type: ignore[arg-type]

    (call,) = fake.calls
    assert call["url"] == f"https://api.heigit.org/openrouteservice/v2/matrix/{profile}"
    assert call["headers"]["Authorization"] == API_KEY
    assert call["headers"]["Content-Type"] == "application/json"
    assert API_KEY not in call["url"]
    payload = call["payload"]
    assert payload["locations"] == [[28.9768, 41.0054], [28.9850, 41.0370]]  # [lon, lat]
    assert payload["sources"] == [0]
    assert payload["destinations"] == [1]
    assert payload["metrics"] == ["duration", "distance"]
    assert payload["units"] == "m"
    assert call["timeout"] > 0


def test_matrix_returns_rounded_ors_estimates_per_source_and_destination() -> None:
    fake = FakeOrs(
        response=lambda _: {
            "durations": [[0, 125.4], [130.6, 0]],
            "distances": [[0, 980.2], [1010.7, 0]],
        }
    )

    rows = client(fake).matrix([SULTANAHMET, TAKSIM], [0, 1], [0, 1], "walking")

    assert rows == [
        [TravelEstimate(0, 0, "ors"), TravelEstimate(125, 980, "ors")],
        [TravelEstimate(131, 1011, "ors"), TravelEstimate(0, 0, "ors")],
    ]


def test_a_pair_ors_cannot_route_comes_back_as_none() -> None:
    fake = FakeOrs(response=lambda _: {"durations": [[None]], "distances": [[None]]})

    assert client(fake).matrix([SULTANAHMET, TAKSIM], [0], [1], "driving") == [[None]]


def test_only_the_locations_a_request_needs_are_sent() -> None:
    fake = FakeOrs()

    client(fake).matrix([SULTANAHMET, TAKSIM, GALATA], [2], [0], "walking")

    payload = fake.calls[0]["payload"]
    assert payload["locations"] == [[28.9744, 41.0256], [28.9768, 41.0054]]
    assert (payload["sources"], payload["destinations"]) == ([0], [1])


def test_a_large_matrix_is_split_so_no_request_exceeds_the_element_limit() -> None:
    places = [Coordinate(41.0 + i / 1000, 28.95 + i / 1000) for i in range(10)]
    fake = FakeOrs()
    split = client(fake, max_elements=25)
    whole = client(FakeOrs(), max_elements=10_000)

    rows = split.matrix(places, list(range(10)), list(range(10)), "walking")

    assert len(fake.calls) > 1
    for call in fake.calls:
        payload = call["payload"]
        assert len(payload["sources"]) * len(payload["destinations"]) <= 25
    assert rows == whole.matrix(places, list(range(10)), list(range(10)), "walking")


def test_destinations_are_split_too_when_one_source_row_is_over_the_limit() -> None:
    places = [Coordinate(41.0 + i / 1000, 28.95) for i in range(7)]
    fake = FakeOrs()

    rows = client(fake, max_elements=3).matrix(places, [0], list(range(7)), "driving")

    assert len(fake.calls) == 3
    assert len(rows) == 1
    assert len(rows[0]) == 7


def test_an_empty_request_does_not_call_ors() -> None:
    fake = FakeOrs()
    assert client(fake).matrix([SULTANAHMET], [], [0], "walking") == []
    assert fake.calls == []


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"durations": [[1, 2]]},
        {"durations": [[1]], "distances": [[1]]},  # one column for two destinations
        {"durations": "x", "distances": "y"},
        {"durations": [[-1, 2]], "distances": [[1, 2]]},
    ],
)
def test_a_malformed_ors_answer_is_reported_as_unavailable(bad: dict[str, Any]) -> None:
    fake = FakeOrs(response=lambda _: bad)
    with pytest.raises(OrsUnavailableError):
        client(fake).matrix([SULTANAHMET, TAKSIM, GALATA], [0], [1, 2], "walking")


def test_a_non_json_answer_is_reported_as_unavailable() -> None:
    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        return b"<html>Bad gateway</html>"

    with pytest.raises(OrsUnavailableError):
        OrsClient(api_key=API_KEY, post=post).matrix([SULTANAHMET, TAKSIM], [0], [1], "walking")


def test_the_api_key_is_never_in_the_client_repr() -> None:
    assert API_KEY not in repr(OrsClient(api_key=API_KEY, post=FakeOrs()))


def test_only_https_base_urls_are_accepted() -> None:
    with pytest.raises(ValueError, match="https"):
        OrsClient(api_key=API_KEY, base_url="http://api.heigit.org/openrouteservice")


def test_element_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_elements"):
        OrsClient(api_key=API_KEY, max_elements=0)


# --- Default HTTP function: errors become OrsUnavailableError ----------------------------------


@dataclass
class FakeResponse:
    body: bytes

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_default_post_sends_a_json_post_and_returns_the_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.request

    from app.route_engine import distance

    seen: dict[str, Any] = {}

    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        seen["request"] = request
        seen["timeout"] = timeout
        return FakeResponse(b'{"ok": true}')

    monkeypatch.setattr(distance.urllib.request, "urlopen", urlopen)

    body = distance.urllib_post(
        "https://ors.example/v2/matrix/foot-walking", {"Authorization": API_KEY}, b"{}", 7.0
    )

    assert body == b'{"ok": true}'
    assert seen["request"].get_method() == "POST"
    assert seen["request"].data == b"{}"
    assert seen["timeout"] == 7.0


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        ("http429", "HTTP 429"),
        ("http500", "HTTP 500"),
        ("http503", "HTTP 503"),
        ("timeout", "timeout"),
        ("network", "network error"),
    ],
)
def test_default_post_turns_failures_into_unavailable_without_the_key(
    monkeypatch: pytest.MonkeyPatch, error: str, reason: str
) -> None:
    import urllib.error

    from app.route_engine import distance

    def urlopen(request: object, timeout: float) -> FakeResponse:
        if error.startswith("http"):
            code = int(error.removeprefix("http"))
            raise urllib.error.HTTPError(
                "https://ors.example",
                code,
                "error",
                {},
                None,  # type: ignore[arg-type]
            )
        if error == "timeout":
            raise TimeoutError("timed out")
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(distance.urllib.request, "urlopen", urlopen)

    with pytest.raises(OrsUnavailableError) as raised:
        distance.urllib_post("https://ors.example/x", {"Authorization": API_KEY}, b"{}", 1.0)

    assert str(raised.value) == reason
    assert API_KEY not in str(raised.value)


# --- Settings -----------------------------------------------------------------------------------


def test_the_default_host_is_heigit_not_the_retired_openrouteservice_host() -> None:
    """EI-03: api.openrouteservice.org is retired in the first week of November 2026."""
    assert Settings(_env_file=None).ors_base_url == "https://api.heigit.org/openrouteservice"
    assert OrsClient(api_key=API_KEY).base_url == "https://api.heigit.org/openrouteservice"


def test_no_client_without_an_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    # litellm loads a local .env into os.environ when it is imported (test collection), so a
    # developer's real key would otherwise reach this test.
    monkeypatch.delenv("ORS_API_KEY", raising=False)
    assert ors_client_from_settings(Settings(_env_file=None)) is None


def test_an_empty_api_key_as_in_env_example_means_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORS_API_KEY", "  ")
    assert ors_client_from_settings(Settings(_env_file=None)) is None


def test_client_from_settings_uses_key_url_and_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORS_API_KEY", API_KEY)
    monkeypatch.setenv("ORS_BASE_URL", "https://ors.example")
    monkeypatch.setenv("ORS_MATRIX_MAX_ELEMENTS", "100")
    settings = Settings(_env_file=None)

    ors = ors_client_from_settings(settings)

    assert isinstance(settings.ors_api_key, SecretStr)
    assert API_KEY not in repr(settings)
    assert ors is not None
    assert ors.base_url == "https://ors.example"
    assert ors.max_elements == 100


def test_ors_client_logs_nothing_with_the_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    client(FakeOrs()).matrix([SULTANAHMET, TAKSIM], [0], [1], "walking")
    assert API_KEY not in caplog.text
