"""Cached Istanbul weather lookup for trip dates (CR-16, NFR-04, NFR-15).

Forecasts are held in process memory only (TTL 3 hours, bounded) and never stored in the database.
Open-Meteo is asked first, then MET Norway (CR-22). Requests outside Open-Meteo's forecast horizon
(today .. today + 15 days) return `out_of_range` without making a network call, so the assistant
gives honest seasonal guidance instead of guessing.
"""

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.core.config import Settings
from app.weather.client import (
    DailyWeather,
    OpenMeteoClient,
    WeatherClient,
    WeatherUnavailableError,
)
from app.weather.met_norway import MetNorwayClient

logger = logging.getLogger(__name__)

# Open-Meteo serves 16 days including today (today + 0 .. today + 15).
MAX_FORECAST_DAYS = 15
CACHE_TTL_SECONDS = 3 * 60 * 60
CACHE_MAX_ENTRIES = 64

WeatherReason = Literal["ok", "disabled", "out_of_range", "unavailable"]


@dataclass(frozen=True)
class WeatherForecast:
    """Weather context passed into the assistant prompt."""

    available: bool
    reason: WeatherReason
    days: list[DailyWeather] = field(default_factory=list)


class WeatherCache:
    """Thread-safe bounded in-memory cache of daily weather ranges."""

    def __init__(
        self,
        *,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        max_entries: int = CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[date, date], tuple[float, list[DailyWeather]]] = (
            OrderedDict()
        )

    def get(self, key: tuple[date, date]) -> list[DailyWeather] | None:
        now = self._clock()
        with self._lock:
            found = self._entries.get(key)
            if found is None:
                return None
            expires_at, days = found
            if now >= expires_at:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return list(days)

    def put(self, key: tuple[date, date], days: list[DailyWeather]) -> None:
        now = self._clock()
        with self._lock:
            self._entries[key] = (now + self._ttl, list(days))
            self._entries.move_to_end(key)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)


class FirstAnswerClient:
    """Asks one source after the other until one gives a forecast (CR-22). Implements NFR-04."""

    def __init__(self, sources: Sequence[WeatherClient]) -> None:
        self.sources = tuple(sources)

    def forecast(self, start_date: date, end_date: date) -> list[DailyWeather]:
        *others, last = self.sources
        for source in others:
            try:
                return source.forecast(start_date, end_date)
            except WeatherUnavailableError as error:
                logger.warning(
                    "Weather lookup failed at %s, asking the next source: %s",
                    type(source).__name__,
                    error,
                )
        return last.forecast(start_date, end_date)


_CACHE = WeatherCache()


def get_weather_cache() -> WeatherCache:
    return _CACHE


def get_weather_client(settings: Settings) -> WeatherClient | None:
    """Return Open-Meteo with MET Norway behind it when weather is enabled, else None."""
    if not settings.weather_enabled:
        return None
    return FirstAnswerClient((OpenMeteoClient(), MetNorwayClient()))


def get_trip_weather(
    start_date: date,
    day_count: int,
    *,
    today: date,
    client: WeatherClient | None,
    cache: WeatherCache | None = None,
) -> WeatherForecast:
    """Return Istanbul weather for the trip days within the forecast horizon. Implements NFR-04."""
    if client is None:
        return WeatherForecast(available=False, reason="disabled")
    end_date = start_date + timedelta(days=max(1, day_count) - 1)
    horizon_end = today + timedelta(days=MAX_FORECAST_DAYS)
    window_start = max(start_date, today)
    window_end = min(end_date, horizon_end)
    if window_start > window_end:
        return WeatherForecast(available=False, reason="out_of_range")

    key = (window_start, window_end)
    if cache is not None:
        cached = cache.get(key)
        if cached is not None:
            return WeatherForecast(available=True, reason="ok", days=cached)

    try:
        days = client.forecast(window_start, window_end)
    except WeatherUnavailableError as error:
        logger.warning("Weather lookup failed: %s", error)
        return WeatherForecast(available=False, reason="unavailable")

    if cache is not None:
        cache.put(key, days)
    return WeatherForecast(available=True, reason="ok", days=days)
