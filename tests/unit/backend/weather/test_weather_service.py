"""Unit tests for the Open-Meteo Istanbul weather forecast service (CR-16, NFR-04, NFR-15)."""

import json
import socket
from datetime import date
from typing import Any

import pytest

from app.weather import client as weather_client
from app.weather.client import (
    ISTANBUL_LAT,
    ISTANBUL_LON,
    OpenMeteoClient,
    WeatherUnavailableError,
    wmo_condition,
)
from app.weather.service import (
    CACHE_TTL_SECONDS,
    MAX_FORECAST_DAYS,
    WeatherCache,
    get_trip_weather,
)


def _open_meteo_payload(
    days: list[tuple[str, float, float, int | None, float | None, int]],
) -> bytes:
    return json.dumps(
        {
            "daily": {
                "time": [d[0] for d in days],
                "temperature_2m_min": [d[1] for d in days],
                "temperature_2m_max": [d[2] for d in days],
                "precipitation_probability_max": [d[3] for d in days],
                "precipitation_sum": [d[4] for d in days],
                "weather_code": [d[5] for d in days],
            }
        }
    ).encode()


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class FakeWeatherClient:
    def __init__(self, result: Any = None, *, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[tuple[date, date]] = []

    def forecast(self, start_date: date, end_date: date) -> Any:
        self.calls.append((start_date, end_date))
        if self.error is not None:
            raise self.error
        return self.result


def test_open_meteo_client_parses_daily_forecast_for_fixed_istanbul_coords() -> None:
    seen: list[str] = []

    def fake_get(url: str, timeout: float) -> bytes:
        seen.append(url)
        assert timeout > 0
        return _open_meteo_payload(
            [
                ("2026-12-20", 6.2, 11.8, 75, 4.5, 61),
                ("2026-12-21", 5.0, 10.1, 10, 0.0, 1),
            ]
        )

    client = OpenMeteoClient(get=fake_get)
    days = client.forecast(date(2026, 12, 20), date(2026, 12, 21))

    assert len(seen) == 1
    assert f"latitude={ISTANBUL_LAT}" in seen[0]
    assert f"longitude={ISTANBUL_LON}" in seen[0]
    assert "start_date=2026-12-20" in seen[0]
    assert "end_date=2026-12-21" in seen[0]
    assert "timezone=Europe%2FIstanbul" in seen[0]
    assert len(days) == 2
    assert days[0].date == date(2026, 12, 20)
    assert days[0].temp_min_c == 6
    assert days[0].temp_max_c == 12
    assert days[0].rain_probability_pct == 75
    assert days[0].precipitation_mm == 4.5
    assert days[0].condition == "rain"
    assert days[1].condition == "partly_cloudy"


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (0, "clear"),
        (2, "partly_cloudy"),
        (3, "overcast"),
        (45, "fog"),
        (53, "drizzle"),
        (63, "rain"),
        (73, "snow"),
        (80, "showers"),
        (95, "thunderstorm"),
        (999, "unknown"),
    ],
)
def test_wmo_condition_maps_standard_codes(code: int, expected: str) -> None:
    assert wmo_condition(code) == expected


@pytest.mark.parametrize("payload", [b"not json", b"{}", b'{"daily": {"time": ["bad-date"]}}'])
def test_open_meteo_client_raises_unavailable_on_bad_json(payload: bytes) -> None:
    client = OpenMeteoClient(get=lambda _url, _t: payload)

    with pytest.raises(WeatherUnavailableError):
        client.forecast(date(2026, 12, 20), date(2026, 12, 20))


def test_trip_weather_uses_cache_and_expires_after_ttl() -> None:
    clock = FakeClock()
    cache = WeatherCache(clock=clock)
    sample = OpenMeteoClient(
        get=lambda _u, _t: _open_meteo_payload([("2026-12-20", 7.0, 12.0, 20, 0.0, 0)])
    ).forecast(date(2026, 12, 20), date(2026, 12, 20))
    client = FakeWeatherClient(sample)

    first = get_trip_weather(
        date(2026, 12, 20), 1, today=date(2026, 12, 19), client=client, cache=cache
    )
    second = get_trip_weather(
        date(2026, 12, 20), 1, today=date(2026, 12, 19), client=client, cache=cache
    )
    assert first.available is True
    assert first.days == sample
    assert second == first
    assert len(client.calls) == 1

    clock.now += CACHE_TTL_SECONDS + 1
    get_trip_weather(date(2026, 12, 20), 1, today=date(2026, 12, 19), client=client, cache=cache)
    assert len(client.calls) == 2


def test_trip_weather_skips_fetch_when_trip_is_beyond_forecast_horizon() -> None:
    client = FakeWeatherClient([])
    far_start = date(2026, 12, 19)
    # Start beyond MAX_FORECAST_DAYS ahead: no call made.
    beyond = date.fromordinal(far_start.toordinal() + MAX_FORECAST_DAYS + 2)

    forecast = get_trip_weather(beyond, 3, today=far_start, client=client, cache=WeatherCache())

    assert forecast.available is False
    assert forecast.reason == "out_of_range"
    assert forecast.days == []
    assert client.calls == []


def test_trip_weather_fetches_only_overlap_inside_forecast_horizon() -> None:
    today = date(2026, 12, 19)
    horizon = date.fromordinal(today.toordinal() + MAX_FORECAST_DAYS)
    start = date.fromordinal(horizon.toordinal() - 1)
    client = FakeWeatherClient([])

    get_trip_weather(start, 4, today=today, client=client, cache=WeatherCache())

    assert client.calls == [(start, horizon)]


def test_trip_weather_returns_unavailable_on_error_and_does_not_cache_failure() -> None:
    cache = WeatherCache()
    client = FakeWeatherClient(error=WeatherUnavailableError("timeout"))

    first = get_trip_weather(
        date(2026, 12, 20), 2, today=date(2026, 12, 19), client=client, cache=cache
    )
    second = get_trip_weather(
        date(2026, 12, 20), 2, today=date(2026, 12, 19), client=client, cache=cache
    )

    assert first.available is False
    assert first.reason == "unavailable"
    assert second.available is False
    assert len(client.calls) == 2


def test_trip_weather_disabled_when_client_is_none() -> None:
    forecast = get_trip_weather(
        date(2026, 12, 20), 2, today=date(2026, 12, 19), client=None, cache=WeatherCache()
    )

    assert forecast.available is False
    assert forecast.reason == "disabled"


def test_tests_never_call_open_meteo_transport_or_dns(
    weather_api_lookups: list[str],
) -> None:
    with pytest.raises(RuntimeError, match="tests never call"):
        weather_client.TRANSPORT("https://api.open-meteo.com/v1/forecast", 1.0)
    with pytest.raises(RuntimeError, match="tests never call"):
        socket.getaddrinfo("api.open-meteo.com", 443)
    weather_api_lookups.clear()


def test_a_truncated_open_meteo_answer_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-04: a body cut off mid-read (`http.client.IncompleteRead`) is a failed lookup, never
    an error of the text edit that asked."""
    import http.client

    class Truncated:
        def __enter__(self) -> "Truncated":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            raise http.client.IncompleteRead(b'{"daily":', 100)

    monkeypatch.setattr(weather_client.urllib.request, "urlopen", lambda *_a, **_k: Truncated())

    with pytest.raises(WeatherUnavailableError):
        weather_client._default_get("https://open-meteo.test/forecast", 1.0)
