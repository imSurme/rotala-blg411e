"""WBS-4.3 (issue #20): LLM call records become `llm_calls` rows (FR-28).

The recorder writes in its own short transaction, so the rows stay even when the caller's
session rolls back (PR #21 review).
"""

from itertools import count
from typing import Any

import pytest

from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMCallRecord
from app.models.support import LlmCall

RATE_LIMITED = LLMCallRecord("generate", "gemini", "gemini/m", 120, 40, 1500, "rate_limited")
OK = LLMCallRecord("generate", "groq", "groq/m", None, None, 900, "ok")


class FakeSession:
    def __init__(self, ids: "count[int]", *, fail_commit: bool = False) -> None:
        self.added: list[Any] = []
        self.commits = 0
        self.closed = False
        self._ids = ids
        self._fail_commit = fail_commit

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *exc: object) -> None:
        self.closed = True

    def add_all(self, rows: list[Any]) -> None:
        self.added.extend(rows)

    def flush(self) -> None:
        for row in self.added:
            if row.id is None:
                row.id = next(self._ids)

    def commit(self) -> None:
        if self._fail_commit:
            raise RuntimeError("database unavailable")
        self.commits += 1


class FakeSessionFactory:
    def __init__(self, *, fail_commit: bool = False) -> None:
        self.sessions: list[FakeSession] = []
        self._ids = count(1)
        self._fail_commit = fail_commit

    def __call__(self) -> FakeSession:
        session = FakeSession(self._ids, fail_commit=self._fail_commit)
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


def test_the_ids_of_committed_rows_are_kept_in_order() -> None:
    # WBS-4.4 (#108): the generation links its call rows to the new draft
    recorder = DbCallRecorder(FakeSessionFactory())  # type: ignore[arg-type]

    recorder([RATE_LIMITED, OK])
    recorder([OK])

    assert recorder.ids == [1, 2, 3]


def test_rows_that_were_not_committed_give_no_ids() -> None:
    recorder = DbCallRecorder(FakeSessionFactory(fail_commit=True))  # type: ignore[arg-type]

    with pytest.raises(RuntimeError):
        recorder([OK])

    assert recorder.ids == []
