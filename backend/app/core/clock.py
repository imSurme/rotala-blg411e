"""Istanbul time (WBS-3.1, issue #41; NFR-28).

Turkey has kept UTC+03:00 all year since 2016, so a fixed offset is used instead of a time-zone
database: the Docker image (`python:3.13-slim`) may have none, and `tzdata` is installed only on
Windows. Tests fix the clock by replacing `utcnow` (`set_clock` in tests/conftest.py).
"""

from datetime import UTC, date, datetime, timedelta, timezone

ISTANBUL = timezone(timedelta(hours=3), "Istanbul")


def utcnow() -> datetime:
    """The current time in UTC."""
    return datetime.now(UTC)


def today_in_istanbul(now: datetime | None = None) -> date:
    """The calendar date in Istanbul at `now` (default: the current time). Implements NFR-28."""
    moment = now if now is not None else utcnow()
    if moment.tzinfo is None:
        raise ValueError("the moment needs a time zone, e.g. datetime.now(UTC)")
    return moment.astimezone(ISTANBUL).date()
