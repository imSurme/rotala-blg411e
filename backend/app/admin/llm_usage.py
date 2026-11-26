"""The LLM usage per Istanbul day, read from `llm_calls` (WBS-2.2, issue #23 PR D; FR-66, Q-49).

A day is an Istanbul day (NFR-28): the calls are grouped by their time in Istanbul, so a call at
22:30 UTC counts for the next day. Token totals add only the counts a provider reported; a call
without them (`NULL`) still counts as a request.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import ISTANBUL
from app.models.support import LlmCall
from app.schemas.admin import LlmUsageByProvider, LlmUsageDay, LlmUsageReport

MAX_DAYS = 31  # Q-49


class UsageRow(NamedTuple):
    """The calls of one provider with one outcome on one Istanbul day."""

    day: date
    provider: str
    outcome: str
    requests: int
    prompt_tokens: int
    completion_tokens: int


def usage_rows(db: Session, start: date, end: date) -> list[UsageRow]:
    """The calls from `start` to `end`, grouped by Istanbul day, provider and outcome.

    The rows are chosen by their Istanbul day, not by moments computed in Python: the moment
    after the last day does not exist in Python when the last day is 9999-12-31 (`date.max`),
    and any valid date gets an answer (review of PR D). `llm_calls` has no index on
    `created_at`, so this reads the same rows as a time range would.
    """
    offset = ISTANBUL.utcoffset(None)
    # The UTC wall time plus Istanbul's fixed offset, so the result does not depend on the
    # session's time zone or on the server's time-zone database (see app.core.clock).
    istanbul_day = func.date(func.timezone("UTC", LlmCall.created_at) + offset)
    day = istanbul_day.label("day")
    query = (
        select(
            day,
            LlmCall.provider,
            LlmCall.outcome,
            func.count(),
            func.coalesce(func.sum(LlmCall.prompt_tokens), 0),
            func.coalesce(func.sum(LlmCall.completion_tokens), 0),
        )
        .where(istanbul_day.between(start, end))
        .group_by(day, LlmCall.provider, LlmCall.outcome)
    )
    return [UsageRow(*row) for row in db.execute(query)]


def build_report(start: date, end: date, rows: list[UsageRow]) -> LlmUsageReport:
    """One entry for every day from `start` to `end`, with zeros for days without calls."""
    by_day: dict[date, list[UsageRow]] = defaultdict(list)
    for row in rows:
        by_day[row.day].append(row)
    days = []
    for offset in range((end - start).days + 1):
        current = start + timedelta(days=offset)
        groups = sorted(by_day[current], key=lambda row: (row.provider, row.outcome))
        days.append(
            LlmUsageDay(
                date=current,
                requests=sum(row.requests for row in groups),
                prompt_tokens=sum(row.prompt_tokens for row in groups),
                completion_tokens=sum(row.completion_tokens for row in groups),
                by_provider=[
                    LlmUsageByProvider(
                        provider=row.provider,
                        outcome=row.outcome,
                        requests=row.requests,
                        prompt_tokens=row.prompt_tokens,
                        completion_tokens=row.completion_tokens,
                    )
                    for row in groups
                ],
            )
        )
    return LlmUsageReport(from_=start, to=end, days=days)


def llm_usage(db: Session, start: date, end: date) -> LlmUsageReport:
    """The LLM usage of every Istanbul day from `start` to `end`. Implements FR-66 (Q-49)."""
    return build_report(start, end, usage_rows(db, start, end))
