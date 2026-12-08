"""Helpers for the route generation tests (WBS-4.4 B1, #108): places, a scripted LLM, sessions.

The LLM is never called: `ScriptedLLM` stands in for `litellm.completion` and answers from a
script. The endpoint commits the day's count and the LLM call log in sessions of their own
(FR-29, FR-28); `share_sessions` makes those sessions run on the test's connection, so that they
see the test's rows and are rolled back with them.
"""

import json
from collections.abc import Callable, Sequence
from itertools import count
from types import SimpleNamespace
from typing import Any

import litellm
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.generation.service import get_route_completion, get_session_factory

# High ids, so that places committed by these tests never clash with another test's places.
_osm_ids = count(980_000_001)

Step = str | Exception | Callable[[list[dict[str, str]]], str]


def insert_place(
    db: Session,
    name: str,
    category: str,
    *,
    visit_minutes: int = 60,
    popularity: float = 0.5,
) -> int:
    """A place in Fatih, about 85 m from the one inserted before it; returns its id."""
    osm_id = next(_osm_ids)
    return db.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, visit_minutes, hours_status, fee_status)"
            " VALUES ('node', :i, :n, :c,"
            " ST_SetSRID(ST_MakePoint(:lon, 41.01), 4326)::geography,"
            " :p, :v, 'unknown', 'unknown') RETURNING id"
        ),
        {
            "i": osm_id,
            "n": name,
            "c": category,
            "lon": 28.95 + (osm_id % 1000) / 1000,
            "p": popularity,
            "v": visit_minutes,
        },
    ).scalar_one()


def insert_places(db: Session, number: int, category: str = "museum", **kwargs: Any) -> list[int]:
    return [insert_place(db, f"{category} {n}", category, **kwargs) for n in range(number)]


def llm_response(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=2000, completion_tokens=300),
    )


def answer(*days: Sequence[int], explanation: Callable[[int], str] | None = None) -> str:
    """An LLM answer with the given place ids on each day."""
    explain = explanation or (lambda place_id: f"Chosen for your interests ({place_id}).")
    return json.dumps(
        {
            "days": [
                {
                    "day_number": number,
                    "stops": [{"place_id": p, "explanation": explain(p)} for p in places],
                }
                for number, places in enumerate(days, start=1)
            ]
        }
    )


def prompt_data(messages: list[dict[str, str]]) -> dict[str, Any]:
    """The JSON data of the route prompt's user message."""
    return json.loads(messages[1]["content"])


def candidate_ids(messages: list[dict[str, str]]) -> list[int]:
    return [candidate["id"] for candidate in prompt_data(messages)["candidates"]]


def route_from_prompt(
    per_day: int = 2, explanation: Callable[[int], str] | None = None
) -> Callable[[list[dict[str, str]]], str]:
    """A valid answer built from the prompt: the first candidates, `per_day` on each day."""

    def build(messages: list[dict[str, str]]) -> str:
        ids = candidate_ids(messages)
        day_count = len(prompt_data(messages)["trip"]["days"])
        days = [ids[n * per_day : (n + 1) * per_day] for n in range(day_count)]
        return answer(*days, explanation=explanation)

    return build


def rate_limited(model: str) -> Exception:
    return litellm.RateLimitError(message="quota", llm_provider="gemini", model=model)


def timed_out(model: str) -> Exception:
    return litellm.Timeout(message="slow", model=model, llm_provider="groq")


class ScriptedLLM:
    """A stand-in for `litellm.completion`: each call takes the next step; the last one repeats.

    A step is an answer, an exception to raise, or a function of the messages that returns the
    answer. `calls` keeps the model and the messages of every call.
    """

    def __init__(self, *steps: Step) -> None:
        if not steps:
            raise ValueError("the script needs at least one step")
        self._steps = list(steps)
        self.calls: list[tuple[str, list[dict[str, str]]]] = []

    def __call__(self, **request: Any) -> SimpleNamespace:
        self.calls.append((request["model"], request["messages"]))
        step = self._steps.pop(0) if len(self._steps) > 1 else self._steps[0]
        if isinstance(step, Exception):
            raise step
        return llm_response(step(request["messages"]) if callable(step) else step)

    @property
    def models(self) -> list[str]:
        return [model for model, _ in self.calls]


def offline(settings: Any) -> Any:
    """`settings` without an OpenRouteService key, so travel times are never asked of ORS.

    `Settings(_env_file=None)` still reads the process environment, so an `ORS_API_KEY` set in the
    shell would otherwise reach the real service (Celil's review of #129).
    """
    return settings.model_copy(update={"ors_api_key": None})


def use_llm(app: FastAPI, llm: ScriptedLLM) -> None:
    app.dependency_overrides[get_route_completion] = lambda: llm


def share_sessions(app: FastAPI, db_session: Session) -> None:
    """Run the endpoint's own sessions (count, call log) on the test's connection.

    Their commits release a savepoint of the test's transaction, which is rolled back at the end.
    """

    def factory() -> Session:
        return Session(
            bind=db_session.connection(),
            join_transaction_mode="create_savepoint",
            autoflush=False,
            expire_on_commit=False,
        )

    app.dependency_overrides[get_session_factory] = lambda: factory
