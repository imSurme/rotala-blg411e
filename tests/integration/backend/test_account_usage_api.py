"""What is left of the traveler's daily limits, for the account page (CR-19, FR-29)."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

# 00:30 on 24 December in Istanbul, still 23 December in UTC.
NOW = datetime(2026, 12, 23, 21, 30, tzinfo=UTC)
TODAY = date(2026, 12, 24)


@pytest.mark.parametrize(
    ("usage_day", "generations", "text_edits", "routes_left", "messages_left"),
    [
        (None, 0, 0, 5, 50),
        (TODAY, 3, 43, 2, 7),
        (TODAY, 5, 50, 0, 0),
        (TODAY, 9, 60, 0, 0),  # the limit was lowered during the day
        (date(2026, 12, 23), 5, 50, 5, 50),  # yesterday's counts
    ],
)
def test_what_is_left_today(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
    usage_day: date | None,
    generations: int,
    text_edits: int,
    routes_left: int,
    messages_left: int,
) -> None:
    set_clock(NOW)
    user = make_user("elena@example.com")
    user.usage_day, user.generations, user.text_edits = usage_day, generations, text_edits
    db_session.flush()

    response = api_client.get(
        "/api/v1/account/usage",
        headers={"Authorization": f"Bearer {issue_token(user.id, datetime.now(UTC))}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "routes": {"left": routes_left, "limit": 5},
        "messages": {"left": messages_left, "limit": 50},
    }
    db_session.refresh(user)
    assert (user.usage_day, user.generations) == (usage_day, generations)  # reading counts nothing
