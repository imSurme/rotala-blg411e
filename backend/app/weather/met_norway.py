"""The second source of the Istanbul forecast: MET Norway's Locationforecast (CR-22, EI-10).

Asked only when Open-Meteo gives no forecast: Open-Meteo counts its free requests per IP address,
and our free server shares its address with other sites. MET Norway counts them per application,
so every request names Rotala (`client.USER_AGENT`). No key (NFR-26). Only the fixed point in
central Istanbul is sent (NFR-15), never a trip date. Credit: "Data from MET Norway" (CC BY 4.0).

Their terms allow the same request at most every third hour outside the Nordic region, and ours is
always the same one, so its answer is kept in memory for that long.
"""

import json
import math
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.weather import client
from app.weather.client import (
    ISTANBUL_LAT,
    ISTANBUL_LON,
    TIMEOUT_SECONDS,
    DailyWeather,
    GetBytes,
    WeatherCondition,
    WeatherUnavailableError,
)

MET_NORWAY_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
ANSWER_TTL_SECONDS = 3 * 60 * 60

# Türkiye keeps UTC+3 all year.
_ISTANBUL = timezone(timedelta(hours=3))

# From the mildest to the worst: a day gets its worst weather, as in Open-Meteo's daily code.
_BY_SEVERITY: tuple[WeatherCondition, ...] = (
    "unknown",
    "clear",
    "partly_cloudy",
    "overcast",
    "fog",
    "drizzle",
    "rain",
    "showers",
    "snow",
    "thunderstorm",
)

_lock = threading.Lock()
_answer: tuple[float, list[DailyWeather]] | None = None  # when it ends, the days


def forget_answer() -> None:
    """Drop the kept answer (between tests)."""
    global _answer
    with _lock:
        _answer = None


def condition_of(symbol: str) -> WeatherCondition:
    """Our condition for a weather symbol such as `lightrainshowers_day`."""
    name = symbol.split("_")[0]
    if "thunder" in name:
        return "thunderstorm"
    if "snow" in name:
        return "snow"
    if "showers" in name:
        return "showers"
    if "rain" in name or "sleet" in name:
        return "rain"
    return _SKY.get(name, "unknown")


_SKY: dict[str, WeatherCondition] = {
    "clearsky": "clear",
    "fair": "partly_cloudy",
    "partlycloudy": "partly_cloudy",
    "cloudy": "overcast",
    "fog": "fog",
}


class MetNorwayClient:
    """Fetches the Istanbul forecast from MET Norway and sums it up by day."""

    def __init__(
        self,
        *,
        timeout: float = TIMEOUT_SECONDS,
        get: GetBytes | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._timeout = timeout
        self._get = get
        self._clock = clock

    def forecast(self, start_date: date, end_date: date) -> list[DailyWeather]:
        """Daily weather in `[start_date, end_date]`, as far as it reaches. Implements NFR-04."""
        days = [day for day in self._all_days() if start_date <= day.date <= end_date]
        if not days:
            raise WeatherUnavailableError("MET Norway has no forecast for these days")
        return days

    def _all_days(self) -> list[DailyWeather]:
        global _answer
        with _lock:
            if _answer is not None and self._clock() < _answer[0]:
                return _answer[1]
        getter = self._get or client.TRANSPORT
        url = f"{MET_NORWAY_URL}?lat={ISTANBUL_LAT}&lon={ISTANBUL_LON}"
        days = _parse_days(getter(url, self._timeout))
        with _lock:
            _answer = (self._clock() + ANSWER_TTL_SECONDS, days)
        return days


def _parse_days(raw: bytes) -> list[DailyWeather]:
    try:
        entries = json.loads(raw)["properties"]["timeseries"]
        temperatures: dict[date, list[float]] = defaultdict(list)
        rain: dict[date, float] = defaultdict(float)
        conditions: dict[date, list[WeatherCondition]] = defaultdict(list)
        covered = None
        for entry in entries:
            at = datetime.fromisoformat(entry["time"])
            if at.tzinfo is None:
                raise ValueError("a time without its zone")
            start = at.astimezone(_ISTANBUL)
            day = start.date()
            temperatures[day].append(
                _number(entry["data"]["instant"]["details"]["air_temperature"])
            )
            # Hourly at first, then every six hours. The hourly entries also have a six-hour
            # block, which overlaps the next entries.
            for hours in (1, 6):
                block = entry["data"].get(f"next_{hours}_hours")
                if block is None:
                    continue
                details: dict[str, Any] = block["details"]
                rain[day] += _number(details.get("precipitation_amount") or 0)
                conditions[day].append(condition_of(str(block["summary"]["symbol_code"])))
                if hours == 6:
                    for name in ("air_temperature_min", "air_temperature_max"):
                        if name in details:
                            temperatures[day].append(_number(details[name]))
                covered = start + timedelta(hours=hours)
                break
        if covered is None:
            raise ValueError("no forecast in the answer")
        return [
            DailyWeather(
                date=day,
                temp_min_c=round(min(values)),
                temp_max_c=round(max(values)),
                rain_probability_pct=None,  # not given outside the Nordic region
                precipitation_mm=round(rain[day], 1),
                condition=max(conditions[day], key=_BY_SEVERITY.index),
            )
            for day, values in sorted(temperatures.items())
            # The last day may be cut off in the middle.
            if conditions[day] and covered.date() > day
        ]
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise WeatherUnavailableError("unexpected MET Norway response") from None


def _number(value: object) -> float:
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return number
