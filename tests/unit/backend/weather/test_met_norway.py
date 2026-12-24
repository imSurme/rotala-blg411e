"""Unit tests for the second weather source, MET Norway (CR-22, EI-10, NFR-04, NFR-15)."""

import io
import json
import logging
import socket
import urllib.error
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from email.message import Message
from typing import Any

import pytest

from app.core.config import Settings
from app.weather import client as weather_client
from app.weather.client import DailyWeather, OpenMeteoClient, WeatherUnavailableError
from app.weather.met_norway import (
    ANSWER_TTL_SECONDS,
    MetNorwayClient,
    condition_of,
)
from app.weather.service import FirstAnswerClient, get_weather_client

MONDAY = date(2026, 12, 28)
SUNDAY = MONDAY - timedelta(days=1)


def _entry(
    at: datetime,
    temperature: float,
    *,
    hours: int | None,
    rain: float | None = 0.0,
    symbol: str = "fair",
) -> dict[str, Any]:
    data: dict[str, Any] = {"instant": {"details": {"air_temperature": temperature}}}
    if hours is not None:
        data[f"next_{hours}_hours"] = {
            "summary": {"symbol_code": symbol},
            "details": {"precipitation_amount": rain},
        }
    return {"time": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": data}


def _answer(entries: list[dict[str, Any]]) -> bytes:
    return json.dumps({"properties": {"timeseries": entries}}).encode()


def _six_hourly(first: datetime, count: int, **values: Any) -> list[dict[str, Any]]:
    return [_entry(first + timedelta(hours=6 * n), 10.0, hours=6, **values) for n in range(count)]


# 27 Dec 21:00 UTC is midnight of 28 Dec in Istanbul (UTC+3).
MIDNIGHT = datetime(2026, 12, 27, 21, tzinfo=UTC)


def _client(raw: bytes, seen: list[str] | None = None, **options: Any) -> MetNorwayClient:
    def get(url: str, timeout: float) -> bytes:
        assert 0 < timeout <= 3
        if seen is not None:
            seen.append(url)
        return raw

    return MetNorwayClient(get=get, **options)


def test_a_day_is_the_day_in_istanbul() -> None:
    entries = [
        _entry(MIDNIGHT - timedelta(hours=1), 30.0, hours=1, rain=9.0, symbol="heavyrain"),
        *[
            _entry(MIDNIGHT + timedelta(hours=n), 5.0 + n / 4, hours=1, rain=0.1, symbol="cloudy")
            for n in range(24)
        ],
        _entry(MIDNIGHT + timedelta(hours=24), -20.0, hours=1, rain=9.0, symbol="heavysnow"),
    ]

    days = _client(_answer(entries)).forecast(MONDAY, MONDAY)

    assert days == [
        DailyWeather(
            date=MONDAY,
            temp_min_c=5,
            temp_max_c=11,
            rain_probability_pct=None,
            precipitation_mm=2.4,
            condition="overcast",
        )
    ]


def test_only_the_fixed_point_in_istanbul_is_sent() -> None:
    """NFR-15: no trip date and no position of the traveler."""
    seen: list[str] = []

    _client(_answer(_six_hourly(MIDNIGHT, 6)), seen).forecast(MONDAY, MONDAY)

    assert seen == [
        "https://api.met.no/weatherapi/locationforecast/2.0/complete?lat=41.0082&lon=28.9784"
    ]


def test_an_hour_is_not_counted_twice_where_the_steps_grow_to_six_hours() -> None:
    hourly = [_entry(MIDNIGHT + timedelta(hours=n), 8.0, hours=1, rain=1.0) for n in range(6)]
    for entry in hourly:
        entry["data"]["next_6_hours"] = {
            "summary": {"symbol_code": "rain"},
            "details": {"precipitation_amount": 6.0},
        }
    later = _six_hourly(MIDNIGHT + timedelta(hours=6), 5, rain=2.0)

    days = _client(_answer(hourly + later)).forecast(MONDAY, MONDAY)

    assert days[0].precipitation_mm == 6 * 1.0 + 3 * 2.0


def test_the_highest_and_lowest_of_the_six_hours_count() -> None:
    entries = _six_hourly(MIDNIGHT, 6)
    entries[1]["data"]["next_6_hours"]["details"] |= {
        "air_temperature_max": 14.4,
        "air_temperature_min": 3.6,
    }

    day = _client(_answer(entries)).forecast(MONDAY, MONDAY)[0]

    assert (day.temp_min_c, day.temp_max_c) == (4, 14)


def test_an_empty_amount_of_rain_does_not_cost_us_the_forecast() -> None:
    dry = _six_hourly(MIDNIGHT, 1, rain=None)
    wet = _six_hourly(MIDNIGHT + timedelta(hours=6), 3, rain=1.5)

    [day] = _client(_answer(dry + wet)).forecast(MONDAY, MONDAY)

    assert day.precipitation_mm == 4.5


def test_a_day_that_the_forecast_does_not_reach_the_end_of_is_left_out() -> None:
    client = _client(_answer(_six_hourly(MIDNIGHT, 6)))  # until Tuesday 06:00 in Istanbul

    days = client.forecast(SUNDAY, MONDAY + timedelta(days=3))

    assert [day.date for day in days] == [MONDAY]
    with pytest.raises(WeatherUnavailableError):
        client.forecast(MONDAY + timedelta(days=5), MONDAY + timedelta(days=6))


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("clearsky_day", "clear"),
        ("fair_night", "partly_cloudy"),
        ("partlycloudy_polartwilight", "partly_cloudy"),
        ("cloudy", "overcast"),
        ("fog", "fog"),
        ("lightrain", "rain"),
        ("heavyrain", "rain"),
        ("sleet", "rain"),
        ("rainshowers_day", "showers"),
        ("lightsleetshowers_day", "showers"),
        ("snow", "snow"),
        ("lightsnowshowers_day", "snow"),
        ("rainandthunder", "thunderstorm"),
        ("snowshowersandthunder_day", "thunderstorm"),
        ("something_new", "unknown"),
    ],
)
def test_the_symbols_become_our_conditions(symbol: str, expected: str) -> None:
    assert condition_of(symbol) == expected


def test_the_worst_weather_of_the_day_names_it() -> None:
    entries = _six_hourly(MIDNIGHT, 6, symbol="clearsky_day")
    entries[2]["data"]["next_6_hours"]["summary"]["symbol_code"] = "snow"
    entries[3]["data"]["next_6_hours"]["summary"]["symbol_code"] = "lightrain"

    assert _client(_answer(entries)).forecast(MONDAY, MONDAY)[0].condition == "snow"


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        b"[]",
        b"{}",
        b'{"properties": {"timeseries": []}}',
        b'{"properties": {"timeseries": [{"time": "yesterday", "data": {}}]}}',
        b'{"properties": {"timeseries": [{"time": "2026-12-28T00:00:00Z", "data": {}}]}}',
        b'{"properties": {"timeseries": [{"time": "2026-12-28T00:00:00", "data": '
        b'{"instant": {"details": {"air_temperature": 5}}}}]}}',
        b'{"properties": {"timeseries": [{"time": "2026-12-28T00:00:00Z", "data": '
        b'{"instant": {"details": {"air_temperature": NaN}}}}]}}',
    ],
)
def test_an_answer_we_cannot_read_is_no_forecast(raw: bytes) -> None:
    with pytest.raises(WeatherUnavailableError):
        _client(raw).forecast(MONDAY, MONDAY)


def test_the_answer_is_asked_again_only_after_three_hours() -> None:
    """Their terms: the same request at most every third hour outside the Nordic region."""
    now = [100.0]
    seen: list[str] = []
    raw = _answer(_six_hourly(MIDNIGHT, 12))

    def client() -> MetNorwayClient:  # one for each question, as in the app
        return _client(raw, seen, clock=lambda: now[0])

    client().forecast(MONDAY, MONDAY)
    client().forecast(MONDAY + timedelta(days=1), MONDAY + timedelta(days=1))
    assert len(seen) == 1

    now[0] += ANSWER_TTL_SECONDS
    client().forecast(MONDAY, MONDAY)
    assert len(seen) == 2


class _Source:
    def __init__(self, answer: list[DailyWeather] | Exception) -> None:
        self.answer = answer
        self.calls = 0

    def forecast(self, start_date: date, end_date: date) -> list[DailyWeather]:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


DAY = DailyWeather(MONDAY, 5, 9, None, 1.0, "rain")


def test_the_second_source_is_asked_only_when_the_first_gives_no_forecast(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first, second = _Source([DAY]), _Source([])
    assert FirstAnswerClient((first, second)).forecast(MONDAY, MONDAY) == [DAY]
    assert second.calls == 0

    first, second = _Source(WeatherUnavailableError("HTTP 429")), _Source([DAY])
    with caplog.at_level(logging.WARNING):
        assert FirstAnswerClient((first, second)).forecast(MONDAY, MONDAY) == [DAY]
    assert "HTTP 429" in caplog.text


def test_no_source_answers() -> None:
    sources = (
        _Source(WeatherUnavailableError("HTTP 429")),
        _Source(WeatherUnavailableError("timeout")),
    )

    with pytest.raises(WeatherUnavailableError, match="timeout"):
        FirstAnswerClient(sources).forecast(MONDAY, MONDAY)


def test_the_app_asks_open_meteo_first_and_then_met_norway() -> None:
    client = get_weather_client(Settings(weather_enabled=True))

    assert isinstance(client, FirstAnswerClient)
    assert [type(source) for source in client.sources] == [OpenMeteoClient, MetNorwayClient]
    assert get_weather_client(Settings(weather_enabled=False)) is None


def _urlopen(result: Callable[[Any], Any]) -> Callable[..., Any]:
    return lambda request, **_: result(request)


def test_the_log_says_which_status_a_source_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: Any) -> Any:
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", Message(), io.BytesIO(b"")
        )

    monkeypatch.setattr(weather_client.urllib.request, "urlopen", _urlopen(refuse))

    with pytest.raises(WeatherUnavailableError, match=r"^HTTP 429$"):
        weather_client._default_get("https://weather.test/", 1.0)


def test_every_request_names_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """MET Norway refuses a request that does not say which application sends it."""
    seen: list[str | None] = []

    def answer(request: Any) -> Any:
        seen.append(request.get_header("User-agent"))
        return io.BytesIO(b"{}")

    monkeypatch.setattr(weather_client.urllib.request, "urlopen", _urlopen(answer))

    weather_client._default_get("https://weather.test/", 1.0)

    assert seen == ["Rotala (https://rotala-web.onrender.com)"]


def test_tests_never_reach_met_norway(weather_api_lookups: list[str]) -> None:
    with pytest.raises(RuntimeError, match="tests never call"):
        socket.getaddrinfo("api.met.no", 443)
    weather_api_lookups.clear()
