"""WBS-4.3 (issue #20): LLM call records become `llm_calls` rows (FR-28).

The recorder writes in its own short transaction, so the rows stay even when the caller's
session rolls back (PR #21 review).
"""

from typing import Any

from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMCallRecord
from app.models.support import LlmCall

RATE_LIMITED = LLMCallRecord("generate", "gemini", "gemini/m", 120, 40, 1500, "rate_limited")
OK = LLMCallRecord("generate", "groq", "groq/m", None, None, 900, "ok")


class FakeSession:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.commits = 0
        self.closed = False

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *exc: object) -> None:
        self.closed = True

    def add_all(self, rows: list[Any]) -> None:
        self.added.extend(rows)

    def commit(self) -> None:
        self.commits += 1


class FakeSessionFactory:
    def __init__(self) -> None:
        self.sessions: list[FakeSession] = []

    def __call__(self) -> FakeSession:
        session = FakeSession()
        self.sessions.append(session)
        return session


def test_each_record_becomes_one_row() -> None:
    factory = FakeSessionFactory()

    DbCallRecorder(factory)([RATE_LIMITED, OK])  # type: ignore[arg-type]

    [session] = factory.sessions
    assert len(session.added) == 2
    first = session.added[0]
    assert isinstance(first, LlmCall)
    assert (
        first.purpose,
        first.provider,
        first.model,
        first.prompt_tokens,
        first.completion_tokens,
        first.latency_ms,
        first.outcome,
        first.route_id,
    ) == ("generate", "gemini", "gemini/m", 120, 40, 1500, "rate_limited", None)
    assert session.added[1].prompt_tokens is None


def test_one_own_session_and_one_commit_per_attempt() -> None:
    factory = FakeSessionFactory()
    recorder = DbCallRecorder(factory)  # type: ignore[arg-type]

    recorder([RATE_LIMITED, OK])
    recorder([OK])

    assert [(len(s.added), s.commits, s.closed) for s in factory.sessions] == [
        (2, 1, True),
        (1, 1, True),
    ]


def test_no_session_for_an_empty_batch() -> None:
    factory = FakeSessionFactory()

    DbCallRecorder(factory)([])  # type: ignore[arg-type]

    assert factory.sessions == []
