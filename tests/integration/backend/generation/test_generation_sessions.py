"""Route generation with one session per request and committed data, as in the app (WBS-4.4 B1, B2).

FR-29: the day's count is committed in a session of its own just before the first LLM call, so a
generation that fails afterwards keeps it, and parallel requests of one traveler never get past
the limit. FR-28: the call log of a failed generation stays, without a route. These tests commit
their rows and delete exactly what they created afterwards.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    insert_places,
    route_from_prompt,
    timed_out,
)

from app.generation import service
from app.generation.service import get_route_completion, get_session_factory
from app.llm.call_log import DbCallRecorder
from app.models import LlmCall, User

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
# Before any real date these tests run on: the drafts are committed with the database's now() as
# `updated_at`, and a clock fixed more than 7 days after it would let one request's
# `create_draft` delete another's new draft as expired (FR-64).
NOW = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
TODAY = date(2026, 11, 20)
TRIP: dict[str, Any] = {
    "start_date": "2026-12-21",
    "day_count": 2,
    "budget_try": "8000.00",
    "budget_level": "economy",
    "pace": "normal",
    "interests": ["museum"],
}


@pytest.fixture(autouse=True)
def _today_is_20_november(set_clock: Callable[[datetime], None]) -> None:
    set_clock(NOW)


@pytest.fixture
def recorders(monkeypatch: pytest.MonkeyPatch) -> list[DbCallRecorder]:
    """Every call log recorder the endpoint creates, so a test deletes only their rows."""
    created: list[DbCallRecorder] = []

    def recorder(*args: Any, **kwargs: Any) -> DbCallRecorder:
        created.append(DbCallRecorder(*args, **kwargs))
        return created[-1]

    monkeypatch.setattr(service, "DbCallRecorder", recorder)
    return created


@pytest.fixture
def world(engine: Engine, recorders: list[DbCallRecorder]) -> Iterator[dict[str, Any]]:
    """A committed traveler and four museums; removed with their routes and LLM calls after."""
    with Session(engine) as session:
        user = User(email=f"gen-{uuid.uuid4().hex[:12]}@example.com", password_hash="x")  # noqa: S106
        session.add(user)
        session.flush()
        places = insert_places(session, 4, "museum")
        session.commit()
        user_id = user.id
    yield {"user_id": user_id, "places": places, "recorders": recorders}
    call_ids = [call_id for recorder in recorders for call_id in recorder.ids]
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
        connection.execute(delete(LlmCall).where(LlmCall.id.in_(call_ids)))
        connection.execute(text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": places})


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM(route_from_prompt(per_day=1))


@pytest.fixture
def client(engine: Engine, api_settings: Any, llm: ScriptedLLM) -> Iterator[TestClient]:
    """The app with its own session for every request and real commits."""
    from app.db.session import get_db
    from app.main import create_app

    app = create_app(api_settings)

    def one_session_per_request() -> Iterator[Session]:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    app.dependency_overrides[get_db] = one_session_per_request
    app.dependency_overrides[get_session_factory] = lambda: sessions
    app.dependency_overrides[get_route_completion] = lambda: llm
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def headers(world: dict[str, Any], issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(world['user_id'])}"}


def stored_counts(engine: Engine, user_id: uuid.UUID) -> tuple[date | None, int]:
    with Session(engine) as session:
        row = session.execute(
            text("SELECT usage_day, generations FROM users WHERE id = :id"), {"id": user_id}
        ).one()
        return row.usage_day, row.generations


def stored_routes(engine: Engine, user_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return session.scalar(
            text("SELECT count(*) FROM routes WHERE user_id = :id"), {"id": user_id}
        )


def test_a_generation_that_fails_after_the_first_llm_call_is_still_counted(
    engine: Engine,
    client: TestClient,
    world: dict[str, Any],
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing = ScriptedLLM(timed_out("gemini/gemini-3.5-flash-lite"))  # every model times out
    client.app.dependency_overrides[get_route_completion] = lambda: failing  # type: ignore[attr-defined]

    def broken(*args: Any, **kwargs: Any) -> Any:  # Rotala's own route cannot be stored
        raise OperationalError("INSERT INTO routes", {}, Exception("database is gone"))

    monkeypatch.setattr(service, "create_draft", broken)

    response = client.post(ROUTES, json=TRIP, headers=headers)

    assert response.status_code == 503
    assert stored_counts(engine, world["user_id"]) == (TODAY, 1)
    assert stored_routes(engine, world["user_id"]) == 0
    with Session(engine) as session:
        [recorder] = world["recorders"]
        rows = session.scalars(
            select(LlmCall).where(LlmCall.id.in_(recorder.ids)).order_by(LlmCall.id)
        ).all()
    assert [(row.outcome, row.route_id) for row in rows] == [("timeout", None)] * 3
    assert len(failing.calls) == 3  # the chain's three models, once


def test_a_successful_generation_commits_the_draft_and_links_its_calls(
    engine: Engine, client: TestClient, world: dict[str, Any], headers: dict[str, str]
) -> None:
    response = client.post(ROUTES, json=TRIP, headers=headers)

    assert response.status_code == 201
    route_id = uuid.UUID(response.json()["id"])
    with Session(engine) as session:
        linked = session.scalar(
            select(func.count()).select_from(LlmCall).where(LlmCall.route_id == route_id)
        )
    assert linked == 1
    assert stored_routes(engine, world["user_id"]) == 1
    assert stored_counts(engine, world["user_id"]) == (TODAY, 1)


def test_parallel_requests_of_one_traveler_never_get_past_the_limit(
    engine: Engine,
    client: TestClient,
    world: dict[str, Any],
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.app.state.settings = client.app.state.settings.model_copy(  # type: ignore[attr-defined]
        update={"route_generations_per_day": 2}
    )
    requests = 4
    # Every request has passed the early check before any of them adds its count.
    everyone_checked = threading.Barrier(requests, timeout=30)
    real_count = service.count_generation

    def count_after_everyone(*args: Any, **kwargs: Any) -> bool:
        everyone_checked.wait()
        return real_count(*args, **kwargs)

    monkeypatch.setattr(service, "count_generation", count_after_everyone)

    with ThreadPoolExecutor(requests) as pool:
        statuses = sorted(
            pool.map(
                lambda _: client.post(ROUTES, json=TRIP, headers=headers).status_code,
                range(requests),
            )
        )

    assert statuses == [201, 201, 429, 429]
    assert stored_counts(engine, world["user_id"]) == (TODAY, 2)
    assert stored_routes(engine, world["user_id"]) == 2


def test_a_generation_keeps_the_drafts_the_traveler_just_made(
    engine: Engine, client: TestClient, world: dict[str, Any], headers: dict[str, str]
) -> None:
    # FR-64 deletes drafts unchanged for 7 days only: a draft committed a moment ago stays.
    assert client.post(ROUTES, json=TRIP, headers=headers).status_code == 201
    assert client.post(ROUTES, json=TRIP, headers=headers).status_code == 201

    assert stored_routes(engine, world["user_id"]) == 2
