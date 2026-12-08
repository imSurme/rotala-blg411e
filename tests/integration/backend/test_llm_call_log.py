"""WBS-4.3 (issue #20): LLM call records are stored in the real `llm_calls` table (FR-28).

The recorder commits in its own session, so these tests delete the rows they wrote.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMCallRecord
from app.models.support import LlmCall

pytestmark = pytest.mark.integration


@pytest.fixture
def recorder(engine: Engine) -> Iterator[DbCallRecorder]:
    with Session(engine) as session:
        session.execute(delete(LlmCall))
        session.commit()
    yield DbCallRecorder(sessionmaker(bind=engine))
    with Session(engine) as session:
        session.execute(delete(LlmCall))
        session.commit()


def stored(engine: Engine) -> list[LlmCall]:
    with Session(engine) as session:
        return list(session.scalars(select(LlmCall).order_by(LlmCall.id)))


@pytest.mark.parametrize("outcome", ["ok", "invalid_output", "timeout", "rate_limited", "error"])
@pytest.mark.parametrize("purpose", ["generate", "repair", "edit_parse"])
def test_every_purpose_and_outcome_is_stored(
    engine: Engine, recorder: DbCallRecorder, purpose: str, outcome: str
) -> None:
    recorder([LLMCallRecord(purpose, "gemini", "gemini/gemini-3.8-flash", 1, 2, 3, outcome)])  # type: ignore[arg-type]

    [row] = stored(engine)

    assert (row.purpose, row.outcome, row.prompt_tokens, row.latency_ms) == (purpose, outcome, 1, 3)
    assert row.created_at is not None


def test_null_token_counts_are_stored(engine: Engine, recorder: DbCallRecorder) -> None:
    recorder([LLMCallRecord("generate", "groq", "groq/m", None, None, 0, "timeout")])

    [row] = stored(engine)

    assert (row.prompt_tokens, row.completion_tokens) == (None, None)


def test_records_survive_a_rollback_of_the_callers_session(
    engine: Engine, recorder: DbCallRecorder
) -> None:
    # FR-28 / NFR-26: a failed generation must still leave its LLM calls in the log.
    with Session(engine) as caller:
        caller.add(LlmCall(purpose="generate", provider="x", model="x/caller", outcome="ok"))
        caller.flush()
        recorder(
            [
                LLMCallRecord("generate", "gemini", "gemini/a", 10, 0, 50, "rate_limited"),
                LLMCallRecord("generate", "groq", "groq/b", 10, 5, 80, "ok"),
            ]
        )
        caller.rollback()

    assert [(r.model, r.outcome) for r in stored(engine)] == [
        ("gemini/a", "rate_limited"),
        ("groq/b", "ok"),
    ]


def test_the_ids_of_stored_rows_are_kept_for_linking_them_to_the_route(
    engine: Engine, recorder: DbCallRecorder
) -> None:
    # WBS-4.4 (#108): the generation links its call rows to the new draft (DatabaseSchema §3.4)
    recorder([LLMCallRecord("generate", "gemini", "gemini/a", 10, 0, 50, "invalid_output")])
    recorder(
        [
            LLMCallRecord("generate", "gemini", "gemini/a", 10, 0, 50, "rate_limited"),
            LLMCallRecord("generate", "groq", "groq/b", 10, 5, 80, "ok"),
        ]
    )

    assert recorder.ids == [row.id for row in stored(engine)]
    assert len(recorder.ids) == 3


def test_a_new_recorder_has_no_ids(recorder: DbCallRecorder) -> None:
    assert recorder.ids == []
