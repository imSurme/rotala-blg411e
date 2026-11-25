"""GET /api/v1/admin/llm-usage on the real `llm_calls` table (WBS-2.2, #23 PR D).

FR-66 (verification: an integration test on fixture LLM records), FR-16, NFR-15, Q-49. The
fixture rows sit in the test's transaction, which is rolled back afterwards.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.support import LlmCall

pytestmark = pytest.mark.integration

USAGE = "/api/v1/admin/llm-usage"
DEC_1_TO_3 = {"from": "2026-12-01", "to": "2026-12-03"}
IST = timezone(timedelta(hours=3))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def call(
    at: datetime,
    provider: str = "gemini",
    outcome: str = "ok",
    prompt_tokens: int | None = 1000,
    completion_tokens: int | None = 100,
) -> LlmCall:
    return LlmCall(
        purpose="generate",
        provider=provider,
        model=f"{provider}/some-model",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=1200,
        outcome=outcome,
        created_at=at,
    )


@pytest.fixture
def calls(db_session: Session) -> None:
    db_session.add_all(
        [
            # Outside the range: the last minute of 30 Nov and the first of 4 Dec in Istanbul.
            call(datetime(2026, 11, 30, 23, 59, tzinfo=IST)),
            call(datetime(2026, 12, 4, 0, 0, tzinfo=IST)),
            # 1 Dec in Istanbul.
            call(
                datetime(2026, 12, 1, 0, 0, tzinfo=IST), prompt_tokens=3000, completion_tokens=500
            ),
            call(
                datetime(2026, 12, 1, 23, 59, tzinfo=IST), prompt_tokens=2000, completion_tokens=400
            ),
            call(
                datetime(2026, 12, 1, 14, 0, tzinfo=IST),
                outcome="rate_limited",
                prompt_tokens=None,  # no usage reported: not counted as tokens
                completion_tokens=None,
            ),
            call(datetime(2026, 12, 1, 15, 0, tzinfo=IST), provider="groq", completion_tokens=None),
            # 3 Dec in Istanbul, although still 2 Dec in UTC (22:30 UTC).
            call(datetime(2026, 12, 2, 22, 30, tzinfo=UTC), outcome="invalid_output"),
        ]
    )
    db_session.flush()


@pytest.mark.usefixtures("calls")
def test_an_administrator_sees_the_usage_per_istanbul_day(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")

    response = api_client.get(USAGE, params=DEC_1_TO_3, headers=bearer(issue_token(zeynep.id)))

    assert response.status_code == 200
    assert response.json() == {
        "from": "2026-12-01",
        "to": "2026-12-03",
        "days": [
            {
                "date": "2026-12-01",
                "requests": 4,
                "prompt_tokens": 6000,
                "completion_tokens": 900,
                "by_provider": [
                    {
                        "provider": "gemini",
                        "outcome": "ok",
                        "requests": 2,
                        "prompt_tokens": 5000,
                        "completion_tokens": 900,
                    },
                    {
                        "provider": "gemini",
                        "outcome": "rate_limited",
                        "requests": 1,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                    },
                    {
                        "provider": "groq",
                        "outcome": "ok",
                        "requests": 1,
                        "prompt_tokens": 1000,
                        "completion_tokens": 0,
                    },
                ],
            },
            {
                "date": "2026-12-02",
                "requests": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "by_provider": [],
            },
            {
                "date": "2026-12-03",
                "requests": 1,
                "prompt_tokens": 1000,
                "completion_tokens": 100,
                "by_provider": [
                    {
                        "provider": "gemini",
                        "outcome": "invalid_output",
                        "requests": 1,
                        "prompt_tokens": 1000,
                        "completion_tokens": 100,
                    }
                ],
            },
        ],
    }


def test_a_range_without_calls_has_zero_days(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")

    response = api_client.get(USAGE, params=DEC_1_TO_3, headers=bearer(issue_token(zeynep.id)))

    assert response.status_code == 200
    assert [(d["date"], d["requests"]) for d in response.json()["days"]] == [
        ("2026-12-01", 0),
        ("2026-12-02", 0),
        ("2026-12-03", 0),
    ]


@pytest.mark.parametrize(
    "day",
    [date.max, date.min],  # 9999-12-31 and 0001-01-01: the first and last dates a client can send
    ids=str,
)
def test_the_first_and_last_representable_days_are_reported(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any, day: date
) -> None:
    # Review of PR D (Celil, 18 Nov): from=to=9999-12-31 got 500, because the end of the last
    # day lies beyond the latest date Python can hold. Any valid date must give an answer;
    # the contract sets no range of business dates, only at most 31 days.
    db_session.add(call(datetime.combine(day, time(12, 0), IST)))
    db_session.flush()
    zeynep = make_user("zeynep@example.com", role="admin")
    params = {"from": day.isoformat(), "to": day.isoformat()}

    response = api_client.get(USAGE, params=params, headers=bearer(issue_token(zeynep.id)))

    assert response.status_code == 200
    [entry] = response.json()["days"]
    assert (entry["date"], entry["requests"]) == (day.isoformat(), 1)


def test_the_last_31_representable_days_are_reported(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")
    params = {"from": "9999-12-01", "to": "9999-12-31"}

    response = api_client.get(USAGE, params=params, headers=bearer(issue_token(zeynep.id)))

    assert response.status_code == 200
    assert len(response.json()["days"]) == 31


@pytest.mark.usefixtures("calls")
def test_a_traveler_gets_403(api_client: TestClient, make_user: Any, issue_token: Any) -> None:
    caner = make_user("caner@example.com")

    response = api_client.get(USAGE, params=DEC_1_TO_3, headers=bearer(issue_token(caner.id)))

    assert (response.status_code, response.json()) == (
        403,
        {"detail": "Administrator role required"},
    )


def test_no_token_gets_401(api_client: TestClient) -> None:
    response = api_client.get(USAGE, params=DEC_1_TO_3)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
