"""Open-Meteo HTTP client for fixed-coordinate Istanbul daily forecasts (CR-16, NFR-04, NFR-15).

Uses only Python's standard library (`urllib.request`, Q-24) and fixed Istanbul city-center
coordinates — never the traveler's accommodation or any personal data (NFR-15). Open-Meteo is
free and requires no API key (NFR-26). `TRANSPORT` is replaceable so tests never touch the network.
"""

import http.client
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

logger = logging.getLogger(__name__)

# Fixed Istanbul city center (Sultanahmet / Eminönü): never user coordinates (NFR-15).
ISTANBUL_LAT = 41.0082
ISTANBUL_LON = 28.9784
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 2.5

WeatherCondition = Literal[
    "clear",
    "partly_cloudy",
    "overcast",
    "fog",
    "drizzle",
    "rain",
    "snow",
    "showers",
    "thunderstorm",
    "unknown",
]

# Who asks, with a link: MET Norway's terms want it, and it helps Open-Meteo to tell us apart.
USER_AGENT = "Rotala (https://rotala-web.onrender.com)"

GetBytes = Callable[[str, float], bytes]


class WeatherUnavailableError(Exception):
    """Raised when Open-Meteo does not return a usable forecast."""


@dataclass(frozen=True)
class DailyWeather:
    """One day's Istanbul forecast summary, rounded for compact LLM context."""

    date: date
    temp_min_c: int
    temp_max_c: int
    rain_probability_pct: int | None
    precipitation_mm: float | None
    condition: WeatherCondition


class WeatherClient(Protocol):
    def forecast(self, start_date: date, end_date: date) -> list[DailyWeather]: ...


def wmo_condition(code: int) -> WeatherCondition:
    """Map WMO weather interpretation code (0-99) to a concise condition label."""
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly_cloudy"
    if code == 3:
        return "overcast"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57):
        return "drizzle"
    if code in (61, 63, 65, 66, 67):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (80, 81, 82):
        return "showers"
    if code in (95, 96, 99):
        return "thunderstorm"
    return "unknown"


def _default_get(url: str, timeout: float) -> bytes:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return bytes(response.read())
    except urllib.error.HTTPError as error:  # 429: too many requests from this IP address
        raise WeatherUnavailableError(f"HTTP {error.code}") from None
    # HTTPException: e.g. IncompleteRead, a body cut off mid-read (NFR-04).
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        raise WeatherUnavailableError(type(error).__name__) from None


# Replaced in tests/conftest.py so tests can never open an outbound connection.
TRANSPORT: GetBytes = _default_get


class OpenMeteoClient:
    """Fetches daily Istanbul forecasts from Open-Meteo."""

    def __init__(
        self,
        *,
        base_url: str = OPEN_METEO_URL,
        timeout: float = TIMEOUT_SECONDS,
        get: GetBytes | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._get = get

    def forecast(self, start_date: date, end_date: date) -> list[DailyWeather]:
        """Fetch daily weather for `[start_date, end_date]` in Istanbul time. Implements NFR-04."""
        params = urllib.parse.urlencode(
            {
                "latitude": ISTANBUL_LAT,
                "longitude": ISTANBUL_LON,
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,precipitation_sum"
                ),
                "timezone": "Europe/Istanbul",
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            }
        )
        url = f"{self._base_url}?{params}"
        getter = self._get or TRANSPORT
        raw = getter(url, self._timeout)
        return _parse_daily(raw)


def _parse_daily(raw: bytes) -> list[DailyWeather]:
    try:
        payload = json.loads(raw)
        daily = payload["daily"]
        times = daily["time"]
        mins = daily["temperature_2m_min"]
        maxs = daily["temperature_2m_max"]
        probs = daily.get("precipitation_probability_max") or [None] * len(times)
        precs = daily.get("precipitation_sum") or [None] * len(times)
        codes = daily["weather_code"]
        if not (len(times) == len(mins) == len(maxs) == len(probs) == len(precs) == len(codes)):
            raise ValueError("mismatched daily arrays")
        days: list[DailyWeather] = []
        for day_str, t_min, t_max, prob, prec, code in zip(
            times, mins, maxs, probs, precs, codes, strict=True
        ):
            days.append(
                DailyWeather(
                    date=date.fromisoformat(str(day_str)),
                    temp_min_c=round(float(t_min)),
                    temp_max_c=round(float(t_max)),
                    rain_probability_pct=None if prob is None else round(float(prob)),
                    precipitation_mm=None if prec is None else round(float(prec), 1),
                    condition=wmo_condition(int(code)),
                )
            )
        return days
    except (ValueError, TypeError, KeyError):
        raise WeatherUnavailableError("unexpected Open-Meteo response") from None
