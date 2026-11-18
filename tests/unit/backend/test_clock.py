"""Today's date in Istanbul (WBS-3.1, issue #41; NFR-28, FR-19)."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from app.core import clock


@pytest.mark.parametrize(
    ("moment", "today"),
    [
        (datetime(2026, 12, 17, 20, 59, 59, tzinfo=UTC), date(2026, 12, 17)),  # 23:59:59 there
        (datetime(2026, 12, 17, 21, 0, tzinfo=UTC), date(2026, 12, 18)),  # midnight there
        (datetime(2026, 12, 17, 21, 30, tzinfo=UTC), date(2026, 12, 18)),
        (datetime(2026, 7, 1, 21, 0, tzinfo=UTC), date(2026, 7, 2)),  # no summer time
    ],
)
def test_today_in_istanbul_is_three_hours_ahead_of_utc(moment: datetime, today: date) -> None:
    assert clock.today_in_istanbul(moment) == today


def test_a_moment_in_another_time_zone_is_converted() -> None:
    new_york = datetime(2026, 12, 17, 16, 30, tzinfo=timezone(timedelta(hours=-5)))

    assert clock.today_in_istanbul(new_york) == date(2026, 12, 18)


def test_a_moment_without_a_time_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        clock.today_in_istanbul(datetime(2026, 12, 17, 21, 30))


def test_without_a_moment_the_clock_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "utcnow", lambda: datetime(2026, 12, 17, 21, 30, tzinfo=UTC))

    assert clock.today_in_istanbul() == date(2026, 12, 18)


def test_the_clock_is_in_utc() -> None:
    assert clock.utcnow().utcoffset() == timedelta(0)
