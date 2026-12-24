"""CR-20: the shape of a way from the OpenRouteService Directions API (EI-03).

ORS is never called for real (R-08): every test gives the client a fake HTTP function.
"""

import json
import logging
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.route_engine.directions import DirectionsClient, directions_client_from_settings
from app.route_engine.distance import Coordinate, OrsUnavailableError

API_KEY = "test-key-not-real-123"
A = Coordinate(lat=38.5, lon=-120.2)
B = Coordinate(lat=40.7, lon=-120.95)
C = Coordinate(lat=43.252, lon=-126.453)
# Google's documented example: three points, here the ends of two legs.
SHAPE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
POINTS = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


class FakePost:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, dict[str, str], dict[str, Any], float]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        self.calls.append((url, headers, json.loads(body), timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode()


def answer(geometry: Any = SHAPE, way_points: Any = (0, 1, 2)) -> dict[str, Any]:
    return {"routes": [{"geometry": geometry, "way_points": way_points}]}


@pytest.mark.parametrize(
    ("mode", "profile"), [("walking", "foot-walking"), ("driving", "driving-car")]
)
def test_one_request_carries_the_ends_of_a_chain_of_legs(mode: Any, profile: str) -> None:
    post = FakePost(answer())

    legs = DirectionsClient(API_KEY, post=post).shapes([A, B, C], mode, timeout=3.0)

    [(url, headers, body, timeout)] = post.calls
    assert url == f"https://api.heigit.org/openrouteservice/v2/directions/{profile}/json"
    assert headers["Authorization"] == API_KEY
    assert body == {
        "coordinates": [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]],  # [lon, lat]
        "instructions": False,
        # Topkapı Palace is 356 m from the nearest street for cars; the default ends at 350 m.
        "radiuses": [1000, 1000, 1000],
    }
    assert timeout == 3.0
    assert legs == [POINTS[:2], POINTS[1:]]


def test_a_repeated_point_does_not_move_the_ends_of_the_legs() -> None:
    # Points 0 and 1 are the same: the second leg starts at index 2, not one later.
    post = FakePost(answer("_p~iF~ps|U??_ulLnnqC_mqNvxq`@", [0, 2, 3]))

    legs = DirectionsClient(API_KEY, post=post).shapes([A, B, C], "walking", timeout=3.0)

    assert legs == [POINTS[:2], POINTS[1:]]


@pytest.mark.parametrize(
    "bad",
    [
        b"<html>",
        [],
        {"routes": []},
        {"routes": [{"geometry": SHAPE}]},
        answer(geometry=None),
        answer(geometry="\x01\x02"),
        answer(way_points=[0, 2]),
        answer(way_points=[0, 1, 3]),
        answer(way_points=[0, 2, 1]),
        answer(way_points=[1, 1, 2]),
        answer(way_points=[0, True, 2]),
        answer(way_points="012"),
    ],
)
def test_a_malformed_answer_is_unavailable(bad: Any) -> None:
    with pytest.raises(OrsUnavailableError, match="unexpected answer"):
        DirectionsClient(API_KEY, post=FakePost(bad)).shapes([A, B, C], "walking", timeout=3.0)


def test_the_key_is_in_no_repr_and_no_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    client = DirectionsClient(API_KEY, post=FakePost(answer()))
    client.shapes([A, B, C], "walking", timeout=3.0)

    assert API_KEY not in repr(client)
    assert API_KEY not in caplog.text


def test_only_https_base_urls_are_accepted() -> None:
    with pytest.raises(ValueError, match="https"):
        DirectionsClient(API_KEY, base_url="http://example.com")


def test_the_client_comes_from_the_same_settings_as_the_travel_times() -> None:
    assert directions_client_from_settings(Settings(_env_file=None, ors_api_key=None)) is None
    client = directions_client_from_settings(
        Settings(
            _env_file=None,
            ors_api_key=SecretStr(API_KEY),
            ors_base_url="https://ors.example.com/",
            ors_timeout_seconds=2.0,
        )
    )
    assert client is not None
    assert (client.base_url, client.timeout) == ("https://ors.example.com", 2.0)
