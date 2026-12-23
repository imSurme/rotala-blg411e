"""FR-29's daily limit of route generations, without a database (WBS-4.4 B1, #108).

The early check reads the counts loaded with the user; the 429 says how many routes were planned
and when the traveler can continue, and `Retry-After` gives the seconds until 00:00 in Istanbul.
The UPDATE that adds the count is in tests/integration/backend/generation/test_usage_counts.py.
"""

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.generation.usage import (
    daily_limit_reached,
    has_generations_left,
    has_text_edits_left,
    seconds_until_midnight,
    text_edit_limit_reached,
)

TODAY = date(2026, 12, 18)


def test_the_limit_is_5_by_default_and_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ROUTE_GENERATIONS_PER_DAY", raising=False)
    assert Settings(_env_file=None).route_generations_per_day == 5

    monkeypatch.setenv("ROUTE_GENERATIONS_PER_DAY", "2")
    assert Settings(_env_file=None).route_generations_per_day == 2


@pytest.mark.parametrize("value", ["0", "-1", "two"])
def test_a_limit_below_one_is_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ROUTE_GENERATIONS_PER_DAY", value)

    with pytest.raises(ValueError, match="route_generations_per_day"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("usage_day", "generations", "left"),
    [
        (None, 0, True),  # never counted
        (TODAY, 4, True),
        (TODAY, 5, False),
        (TODAY, 6, False),  # the limit was lowered during the day
        (date(2026, 12, 17), 5, True),  # yesterday's count
    ],
)
def test_the_early_check_reads_todays_count(
    usage_day: date | None, generations: int, left: bool
) -> None:
    user = SimpleNamespace(usage_day=usage_day, generations=generations)

    assert has_generations_left(user, TODAY, limit=5) is left  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("now", "seconds"),
    [
        (datetime(2026, 12, 18, 9, 0, tzinfo=UTC), 12 * 3600),  # 12:00 in Istanbul
        (datetime(2026, 12, 18, 20, 59, 59, tzinfo=UTC), 1),  # 23:59:59
        (datetime(2026, 12, 18, 20, 59, 59, 500_000, tzinfo=UTC), 1),  # rounded up, never 0
        (datetime(2026, 12, 18, 21, 0, tzinfo=UTC), 24 * 3600),  # 00:00: the next midnight
        (datetime(2026, 12, 31, 22, 30, tzinfo=UTC), 22 * 3600 + 1800),  # into the new year
    ],
)
def test_seconds_until_midnight_in_istanbul(now: datetime, seconds: int) -> None:
    assert seconds_until_midnight(now) == seconds


def test_the_time_must_have_a_time_zone() -> None:
    with pytest.raises(ValueError, match="time zone"):
        seconds_until_midnight(datetime(2026, 12, 18, 9, 0))


@pytest.mark.parametrize(
    ("limit", "text"),
    [
        (5, "You have planned 5 routes today. You can plan again after midnight, Istanbul time."),
        (1, "You have planned 1 route today. You can plan again after midnight, Istanbul time."),
    ],
)
def test_the_429_says_how_many_routes_and_when_to_continue(limit: int, text: str) -> None:
    error = daily_limit_reached(limit, datetime(2026, 12, 18, 9, 0, tzinfo=UTC))

    assert error.status_code == 429
    assert error.detail == text
    assert error.headers == {"Retry-After": str(12 * 3600)}


def test_the_openapi_document_declares_retry_after_and_the_default_limit() -> None:
    from app.main import create_app

    app = create_app(Settings(_env_file=None, jwt_secret_key="x" * 48))
    answer = app.openapi()["paths"]["/api/v1/routes"]["post"]["responses"]["429"]

    assert answer["headers"]["Retry-After"]["schema"]["type"] == "integer"
    assert "ROUTE_GENERATIONS_PER_DAY" in answer["description"]
    assert "default" in answer["description"]


# --- Text edits (FR-29; WBS-6.2, #144) ----------------------------------------------------------


def test_the_text_edit_limit_is_50_by_default_and_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TEXT_EDITS_PER_DAY", raising=False)
    assert Settings(_env_file=None).text_edits_per_day == 50

    monkeypatch.setenv("TEXT_EDITS_PER_DAY", "3")
    assert Settings(_env_file=None).text_edits_per_day == 3


@pytest.mark.parametrize("value", ["0", "-1", "twenty"])
def test_a_text_edit_limit_below_one_is_refused(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("TEXT_EDITS_PER_DAY", value)

    with pytest.raises(ValueError, match="text_edits_per_day"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("usage_day", "text_edits", "left"),
    [
        (None, 0, True),  # never counted
        (TODAY, 19, True),
        (TODAY, 20, False),
        (TODAY, 21, False),  # the limit was lowered during the day
        (date(2026, 12, 17), 20, True),  # yesterday's count
    ],
)
def test_the_early_text_edit_check_reads_todays_count(
    usage_day: date | None, text_edits: int, left: bool
) -> None:
    user = SimpleNamespace(usage_day=usage_day, text_edits=text_edits)

    assert has_text_edits_left(user, TODAY, limit=20) is left  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("limit", "text"),
    [
        (
            20,
            "You have used your 20 text edits today. You can edit by text again after midnight,"
            " Istanbul time. Manual editing is still available.",
        ),
        (
            1,
            "You have used your 1 text edit today. You can edit by text again after midnight,"
            " Istanbul time. Manual editing is still available.",
        ),
    ],
)
def test_the_text_edit_429_says_how_many_and_that_manual_editing_works(
    limit: int, text: str
) -> None:
    error = text_edit_limit_reached(limit, datetime(2026, 12, 18, 9, 0, tzinfo=UTC))

    assert error.status_code == 429
    assert error.detail == text
    assert error.headers == {"Retry-After": str(12 * 3600)}
