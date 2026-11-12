"""The 429 answer of the attempt limit (WBS-2.2; NFR-11)."""

import pytest
from fastapi import status

from app.api.errors import too_many_attempts


@pytest.mark.parametrize(
    ("seconds", "wait"),
    [(1, "1 minute"), (60, "1 minute"), (61, "2 minutes"), (900, "15 minutes")],
)
def test_the_wait_is_given_in_whole_minutes_rounded_up(seconds: int, wait: str) -> None:
    error = too_many_attempts("Try again in {wait}.", seconds)

    assert error.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert error.detail == f"Try again in {wait}."


def test_retry_after_gives_the_exact_seconds() -> None:
    error = too_many_attempts("Try again in {wait}.", 61)

    assert error.headers == {"Retry-After": "61"}
