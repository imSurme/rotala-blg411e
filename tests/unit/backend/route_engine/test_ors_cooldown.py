"""#25: after a timeout, 429, 5xx or network error, ORS is skipped for a while (NFR-01, EI-03).

One validation makes up to four ORS requests (walking and driving matrix, walking and driving legs
from the accommodation). Without a pause, a hanging ORS would cost four timeouts and break the
30-second target of NFR-01; with it, at most one.
"""

import http.client
import json
import urllib.error
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.core.config import Settings
from app.route_engine import distance
from app.route_engine.distance import (
    ORS_COOLDOWN_SECONDS,
    Coordinate,
    OrsClient,
    OrsCooldown,
    OrsUnavailableError,
    ors_client_from_settings,
)

API_KEY = "test-key-not-real-789"
A = Coordinate(lat=41.0086, lon=28.9802)
B = Coordinate(lat=41.0256, lon=28.9744)


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class FlakyOrs:
    """Fails with the given errors in turn, then answers."""

    errors: list[OrsUnavailableError] = field(default_factory=list)
    calls: int = 0

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        payload = json.loads(body)
        n_s, n_d = len(payload["sources"]), len(payload["destinations"])
        return json.dumps(
            {"durations": [[60.0] * n_d] * n_s, "distances": [[100.0] * n_d] * n_s}
        ).encode()


def make(*errors: OrsUnavailableError, **kwargs: Any) -> tuple[OrsClient, FlakyOrs, Clock]:
    clock = Clock()
    fake = FlakyOrs(list(errors))
    cooldown = OrsCooldown(clock=clock)
    return OrsClient(api_key=API_KEY, post=fake, cooldown=cooldown, **kwargs), fake, clock


def ask(client: OrsClient) -> Any:
    return client.matrix([A, B], [0], [1], "walking")


@pytest.mark.parametrize(
    "error",
    [
        OrsUnavailableError("timeout"),
        OrsUnavailableError("network error"),
        OrsUnavailableError("HTTP 429"),
        OrsUnavailableError("HTTP 500"),
        OrsUnavailableError("HTTP 503"),
    ],
)
def test_a_transient_failure_skips_ors_for_the_cooldown(error: OrsUnavailableError) -> None:
    client, fake, clock = make(error)

    with pytest.raises(OrsUnavailableError):
        ask(client)
    clock.now += ORS_COOLDOWN_SECONDS - 1
    with pytest.raises(OrsUnavailableError, match="skipped"):
        ask(client)

    assert fake.calls == 1  # the second request never reached ORS


def test_ors_is_asked_again_when_the_cooldown_is_over() -> None:
    client, fake, clock = make(OrsUnavailableError("timeout"))
    with pytest.raises(OrsUnavailableError):
        ask(client)

    clock.now += ORS_COOLDOWN_SECONDS
    assert ask(client)[0][0] is not None
    assert fake.calls == 2


@pytest.mark.parametrize(
    "error",
    [
        OrsUnavailableError("HTTP 400", transient=False),  # e.g. a request ORS refuses as too large
        OrsUnavailableError("HTTP 401", transient=False),  # a wrong key: waiting does not help
        OrsUnavailableError("unexpected answer", transient=False),
    ],
)
def test_a_permanent_failure_does_not_pause_ors(error: OrsUnavailableError) -> None:
    client, fake, _ = make(error)
    with pytest.raises(OrsUnavailableError):
        ask(client)

    assert ask(client)[0][0] is not None
    assert fake.calls == 2


def test_a_malformed_answer_is_permanent() -> None:
    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        return b"<html>Bad gateway</html>"

    client = OrsClient(api_key=API_KEY, post=post, cooldown=OrsCooldown(clock=Clock()))
    with pytest.raises(OrsUnavailableError) as raised:
        ask(client)
    assert not raised.value.transient


def test_a_split_matrix_stops_after_the_first_timeout() -> None:
    places = [Coordinate(41.0 + i / 1000, 28.95) for i in range(6)]
    client, fake, _ = make(OrsUnavailableError("timeout"), max_elements=6)

    with pytest.raises(OrsUnavailableError):
        client.matrix(places, list(range(6)), list(range(6)), "walking")  # 6 requests of 1 x 6

    assert fake.calls == 1


def test_clients_from_the_settings_share_one_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    """A validation builds its clients from the settings; the pause must hold across them."""
    clock = Clock()
    monkeypatch.setattr(distance, "_SHARED_COOLDOWN", OrsCooldown(clock=clock))
    monkeypatch.setenv("ORS_API_KEY", API_KEY)
    settings = Settings(_env_file=None)
    first, second = ors_client_from_settings(settings), ors_client_from_settings(settings)
    assert first is not None
    assert second is not None
    fake = FlakyOrs([OrsUnavailableError("timeout")])
    first._post = fake
    second._post = fake

    with pytest.raises(OrsUnavailableError):
        first.matrix([A, B], [0], [1], "walking")
    with pytest.raises(OrsUnavailableError, match="skipped"):
        second.matrix([A, B], [0], [1], "driving")
    assert fake.calls == 1


def test_the_timeout_is_five_seconds_and_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    assert OrsClient(api_key=API_KEY).timeout == 5.0
    monkeypatch.setenv("ORS_API_KEY", API_KEY)
    monkeypatch.setenv("ORS_TIMEOUT_SECONDS", "3.5")
    client = ors_client_from_settings(Settings(_env_file=None))
    assert client is not None
    assert client.timeout == 3.5


def test_the_timeout_must_be_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORS_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError, match="ors_timeout_seconds"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("code", "transient"), [(429, True), (500, True), (503, True), (400, False), (401, False)]
)
def test_urllib_post_marks_which_http_errors_are_transient(
    monkeypatch: pytest.MonkeyPatch, code: int, transient: bool
) -> None:
    def urlopen(request: object, timeout: float) -> None:
        raise urllib.error.HTTPError("https://ors.example", code, "error", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(distance.urllib.request, "urlopen", urlopen)
    with pytest.raises(OrsUnavailableError) as raised:
        distance.urllib_post("https://ors.example/x", {}, b"{}", 1.0)
    assert raised.value.transient is transient


@pytest.mark.parametrize("error", [TimeoutError("timed out"), urllib.error.URLError("refused")])
def test_urllib_post_marks_timeouts_and_network_errors_transient(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def urlopen(request: object, timeout: float) -> None:
        raise error

    monkeypatch.setattr(distance.urllib.request, "urlopen", urlopen)
    with pytest.raises(OrsUnavailableError) as raised:
        distance.urllib_post("https://ors.example/x", {}, b"{}", 1.0)
    assert raised.value.transient


@pytest.mark.parametrize(
    "error",
    [http.client.IncompleteRead(b""), http.client.BadStatusLine("garbage")],
)
def test_a_dropped_connection_or_broken_answer_is_transient(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """Review of #39: without this, validation would answer 500 instead of falling back (FR-32)."""

    def urlopen(request: object, timeout: float) -> None:
        raise error

    monkeypatch.setattr(distance.urllib.request, "urlopen", urlopen)
    with pytest.raises(OrsUnavailableError) as raised:
        distance.urllib_post("https://ors.example/x", {}, b"{}", 1.0)
    assert raised.value.transient
    assert str(raised.value) == "network error"
