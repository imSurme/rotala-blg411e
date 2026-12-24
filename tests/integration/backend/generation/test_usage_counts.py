"""The day's route generation count in `users` (FR-29, WBS-4.4 B1; columns from #93).

`count_generation` adds one in a single UPDATE in a session of its own and commits it: it starts
the day again when the Istanbul date has changed (text edits too) and refuses at the limit.
"""

import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.generation.usage import count_generation, count_text_edit, count_translation
from app.models import User

pytestmark = pytest.mark.integration

TODAY = date(2026, 12, 18)


@pytest.fixture
def sessions(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine)


@pytest.fixture
def user_id(engine: Engine) -> Iterator[uuid.UUID]:
    with Session(engine) as session:
        user = User(email=f"count-{uuid.uuid4().hex[:12]}@example.com", password_hash="x")  # noqa: S106
        session.add(user)
        session.commit()
        user_id = user.id
    yield user_id
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})


def set_counts(engine: Engine, user_id: uuid.UUID, day: date | None, gens: int, edits: int) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE users SET usage_day = :d, generations = :g, text_edits = :e WHERE id = :id"
            ),
            {"d": day, "g": gens, "e": edits, "id": user_id},
        )


def counts(engine: Engine, user_id: uuid.UUID) -> tuple[date | None, int, int]:
    with Session(engine) as session:
        row = session.execute(
            text("SELECT usage_day, generations, text_edits FROM users WHERE id = :id"),
            {"id": user_id},
        ).one()
        return row.usage_day, row.generations, row.text_edits


def test_the_first_generation_starts_the_day(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    assert count_generation(sessions, user_id, today=TODAY, limit=5)
    assert counts(engine, user_id) == (TODAY, 1, 0)


def test_a_generation_on_the_same_day_adds_one_and_keeps_the_text_edits(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, TODAY, 3, 7)

    assert count_generation(sessions, user_id, today=TODAY, limit=5)
    assert counts(engine, user_id) == (TODAY, 4, 7)


def test_a_new_day_starts_both_counts_again(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, date(2026, 12, 17), 5, 20)

    assert count_generation(sessions, user_id, today=TODAY, limit=5)
    assert counts(engine, user_id) == (TODAY, 1, 0)


def test_at_the_limit_nothing_is_counted(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, TODAY, 5, 2)

    assert not count_generation(sessions, user_id, today=TODAY, limit=5)
    assert counts(engine, user_id) == (TODAY, 5, 2)


def test_the_count_survives_a_rollback_of_the_callers_session(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    with Session(engine) as caller:
        caller.execute(text("SELECT 1"))
        assert count_generation(sessions, user_id, today=TODAY, limit=5)
        caller.rollback()

    assert counts(engine, user_id) == (TODAY, 1, 0)


def test_parallel_counts_stop_exactly_at_the_limit(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    workers = 6
    start = threading.Barrier(workers, timeout=30)

    def count_once(_: int) -> bool:
        start.wait()
        return count_generation(sessions, user_id, today=TODAY, limit=2)

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(count_once, range(workers)))

    assert sorted(results) == [False] * 4 + [True] * 2
    assert counts(engine, user_id) == (TODAY, 2, 0)


# --- Text edits (FR-29; WBS-6.2, #144) ----------------------------------------------------------


def test_the_first_text_edit_starts_the_day(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    assert count_text_edit(sessions, user_id, today=TODAY, limit=20)
    assert counts(engine, user_id) == (TODAY, 0, 1)


def test_a_text_edit_on_the_same_day_adds_one_and_keeps_the_generations(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, TODAY, 5, 7)

    assert count_text_edit(sessions, user_id, today=TODAY, limit=20)
    assert counts(engine, user_id) == (TODAY, 5, 8)


def test_a_text_edit_on_a_new_day_starts_both_counts_again(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, date(2026, 12, 17), 5, 20)

    assert count_text_edit(sessions, user_id, today=TODAY, limit=20)
    assert counts(engine, user_id) == (TODAY, 0, 1)


def test_at_the_text_edit_limit_nothing_is_counted(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    """Five generations used up do not block text edits: the limits are separate (FR-29)."""
    set_counts(engine, user_id, TODAY, 5, 20)

    assert not count_text_edit(sessions, user_id, today=TODAY, limit=20)
    assert counts(engine, user_id) == (TODAY, 5, 20)


def test_a_text_edit_count_survives_a_rollback_of_the_callers_session(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    with Session(engine) as caller:
        caller.execute(text("SELECT 1"))
        assert count_text_edit(sessions, user_id, today=TODAY, limit=20)
        caller.rollback()

    assert counts(engine, user_id) == (TODAY, 0, 1)


def test_parallel_text_edit_counts_stop_exactly_at_the_limit(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    workers = 6
    start = threading.Barrier(workers, timeout=30)

    def count_once(_: int) -> bool:
        start.wait()
        return count_text_edit(sessions, user_id, today=TODAY, limit=2)

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(count_once, range(workers)))

    assert sorted(results) == [False] * 4 + [True] * 2
    assert counts(engine, user_id) == (TODAY, 0, 2)


def test_a_count_waits_at_most_a_moment_for_a_locked_user_row(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    """Celil on #164: an account deletion holding the user row cannot keep a text edit (which
    holds its route) waiting into a deadlock; the count gives up (`lock_timeout`), so the edit
    answers 503. The other session lets go after 8 s."""
    locked = threading.Event()

    def hold() -> None:
        with engine.connect() as other:
            other.execute(text("SELECT id FROM users WHERE id = :id FOR UPDATE"), {"id": user_id})
            locked.set()
            time.sleep(8)
            other.rollback()

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert locked.wait(10)
        started = time.monotonic()
        with pytest.raises(OperationalError):
            count_text_edit(sessions, user_id, today=TODAY, limit=20)
        assert time.monotonic() - started < 5
    finally:
        holder.join()
    assert counts(engine, user_id) == (None, 0, 0)


# --- Translations of a route's explanations (CR-26) ----------------------------------------------


def translations(engine: Engine, user_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return session.execute(
            text("SELECT translations FROM users WHERE id = :id"), {"id": user_id}
        ).scalar_one()


def test_translations_have_their_own_limit_and_keep_the_other_counts(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID
) -> None:
    set_counts(engine, user_id, TODAY, 5, 50)

    counted = [count_translation(sessions, user_id, today=TODAY, limit=2) for _ in range(3)]

    assert counted == [True, True, False]
    assert translations(engine, user_id) == 2
    assert counts(engine, user_id) == (TODAY, 5, 50)


@pytest.mark.parametrize("count", [count_generation, count_text_edit])
def test_the_other_counts_keep_the_translations_of_the_day_and_a_new_day_starts_them_again(
    engine: Engine, sessions: sessionmaker[Session], user_id: uuid.UUID, count: Any
) -> None:
    assert count_translation(sessions, user_id, today=TODAY, limit=30)

    assert count(sessions, user_id, today=TODAY, limit=5)
    assert translations(engine, user_id) == 1

    assert count(sessions, user_id, today=TODAY + timedelta(days=1), limit=5)
    assert translations(engine, user_id) == 0
