"""Committed data for the saved-route tests that need more than one session (WBS-9.1, #71).

Most tests use `db_session`, which the app shares and which is rolled back. A row lock, or what
a later request sees, needs data that other sessions can see, so these fixtures commit it and
delete exactly the travelers they created afterwards, with their routes.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.models import User


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session whose commits are real."""
    session = Session(engine, expire_on_commit=False)
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def make_traveler(engine: Engine, session: Session) -> Iterator[Callable[[], User]]:
    """Travelers in `session`, to be committed by the test; deleted after it, with their routes."""
    created: list[uuid.UUID] = []

    def make() -> User:
        user = User(
            email=f"saved-routes-{uuid.uuid4().hex[:12]}@example.com",
            password_hash="not a hash",  # noqa: S106 - never logs in
        )
        session.add(user)
        session.flush()
        created.append(user.id)
        return user

    yield make
    session.rollback()
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": created})
