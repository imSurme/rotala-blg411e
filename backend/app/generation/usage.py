"""The daily limits of route generations and text edits (FR-29; WBS-4.4 B1, #108; WBS-6.2, #144).

`users.usage_day` is the Istanbul date of the counts `generations` and `text_edits` (null before
the first count). The endpoint reads them once to refuse early (`has_generations_left`) and adds
the generation just before its first LLM call (`count_generation`), in one UPDATE that starts the
day again when the date has changed and refuses at the limit, so parallel requests never pass it.
The UPDATE is committed in a session of its own (agreed with Celil on #64): a generation that
fails later keeps its count, and the user's row is not locked while the LLM answers.

Text edits are counted the same way (`has_text_edits_left`, `count_text_edit`), against their
own limit: a traveler who has used every generation can still edit by text, and the other way
round. So are the translations of a route's explanations (`has_translations_left`,
`count_translation`, CR-26).
"""

import math
import uuid
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException, status
from sqlalchemy import TextClause, text
from sqlalchemy.orm import Session

from app.core.clock import ISTANBUL
from app.models import User

_COUNT_GENERATION = text(
    """
    UPDATE users SET
        generations = CASE WHEN usage_day = :today THEN generations ELSE 0 END + 1,
        text_edits = CASE WHEN usage_day = :today THEN text_edits ELSE 0 END,
        translations = CASE WHEN usage_day = :today THEN translations ELSE 0 END,
        usage_day = :today
    WHERE id = :id AND (usage_day IS DISTINCT FROM :today OR generations < :limit)
    RETURNING generations
    """
)


_COUNT_TEXT_EDIT = text(
    """
    UPDATE users SET
        generations = CASE WHEN usage_day = :today THEN generations ELSE 0 END,
        text_edits = CASE WHEN usage_day = :today THEN text_edits ELSE 0 END + 1,
        translations = CASE WHEN usage_day = :today THEN translations ELSE 0 END,
        usage_day = :today
    WHERE id = :id AND (usage_day IS DISTINCT FROM :today OR text_edits < :limit)
    RETURNING text_edits
    """
)


_COUNT_TRANSLATION = text(
    """
    UPDATE users SET
        generations = CASE WHEN usage_day = :today THEN generations ELSE 0 END,
        text_edits = CASE WHEN usage_day = :today THEN text_edits ELSE 0 END,
        translations = CASE WHEN usage_day = :today THEN translations ELSE 0 END + 1,
        usage_day = :today
    WHERE id = :id AND (usage_day IS DISTINCT FROM :today OR translations < :limit)
    RETURNING translations
    """
)


def has_generations_left(user: User, today: date, *, limit: int) -> bool:
    """Whether the counts loaded with `user` allow one more generation today (FR-29).

    Only the early refusal: the count itself is checked again when it is added.
    """
    return user.usage_day != today or user.generations < limit


def has_text_edits_left(user: User, today: date, *, limit: int) -> bool:
    """Whether the counts loaded with `user` allow one more text edit today (FR-29)."""
    return user.usage_day != today or user.text_edits < limit


def has_translations_left(user: User, today: date, *, limit: int) -> bool:
    """Whether the counts loaded with `user` allow one more translation today (FR-29, CR-26)."""
    return user.usage_day != today or user.translations < limit


def count_generation(
    sessions: Callable[[], Session], user_id: uuid.UUID, *, today: date, limit: int
) -> bool:
    """Add one generation to the user's count for `today` and commit it. Implements FR-29.

    Runs in a new session from `sessions` and commits there, apart from the caller's
    transaction. Returns False, and changes nothing, when the user has used `limit` generations
    today.
    """
    return _count(sessions, _COUNT_GENERATION, user_id, today=today, limit=limit)


def count_text_edit(
    sessions: Callable[[], Session], user_id: uuid.UUID, *, today: date, limit: int
) -> bool:
    """Add one text edit to the user's count for `today` and commit it. Implements FR-29.

    As `count_generation`, against the text-edit limit; called just before the edit's first LLM
    call, so a regeneration that follows counts as part of the same text edit (Q-88).
    """
    return _count(sessions, _COUNT_TEXT_EDIT, user_id, today=today, limit=limit)


def count_translation(
    sessions: Callable[[], Session], user_id: uuid.UUID, *, today: date, limit: int
) -> bool:
    """Add one translation to the user's count for `today` and commit it. Implements FR-29 (CR-26).

    As `count_generation`, against the translation limit; called just before the LLM call.
    """
    return _count(sessions, _COUNT_TRANSLATION, user_id, today=today, limit=limit)


def _count(
    sessions: Callable[[], Session],
    statement: TextClause,
    user_id: uuid.UUID,
    *,
    today: date,
    limit: int,
) -> bool:
    with sessions() as session:
        # The user's row may be held by an account deletion that waits for the route a text edit
        # holds: give up at once instead of a deadlock, so the request answers 503 (Celil, #164).
        session.execute(text("SET LOCAL lock_timeout = '2s'"))
        counted = session.execute(
            statement, {"today": today, "id": user_id, "limit": limit}
        ).scalar_one_or_none()
        session.commit()
    return counted is not None


def seconds_until_midnight(now: datetime) -> int:
    """Whole seconds from `now` until the next 00:00 in Istanbul, at least 1 (NFR-28)."""
    if now.tzinfo is None:
        raise ValueError("the moment needs a time zone, e.g. datetime.now(UTC)")
    local = now.astimezone(ISTANBUL)
    midnight = datetime.combine(local.date() + timedelta(days=1), time(0), tzinfo=ISTANBUL)
    return max(1, math.ceil((midnight - local).total_seconds()))


def daily_limit_reached(limit: int, now: datetime) -> HTTPException:
    """The 429 of FR-29: how many routes were planned today and when the traveler can go on.

    `Retry-After` gives the seconds until midnight in Istanbul, when the count starts again.
    """
    routes = "route" if limit == 1 else "routes"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"You have planned {limit} {routes} today. "
        "You can plan again after midnight, Istanbul time.",
        headers={"Retry-After": str(seconds_until_midnight(now))},
    )


def text_edit_limit_reached(limit: int, now: datetime) -> HTTPException:
    """The 429 of FR-29 for text edits; manual edits are not limited, so the reply says so."""
    edits = "text edit" if limit == 1 else "text edits"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"You have used your {limit} {edits} today. You can edit by text again after "
        "midnight, Istanbul time. Manual editing is still available.",
        headers={"Retry-After": str(seconds_until_midnight(now))},
    )
