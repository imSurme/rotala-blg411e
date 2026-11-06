"""WBS-4.3 (issue #20): LLM call records are accepted by the real `llm_calls` table (FR-28)."""

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMCallRecord
from app.models.support import LlmCall

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("outcome", ["ok", "invalid_output", "timeout", "rate_limited", "error"])
@pytest.mark.parametrize("purpose", ["generate", "repair", "edit_parse"])
def test_every_purpose_and_outcome_is_stored(engine: Engine, purpose: str, outcome: str) -> None:
    with Session(engine) as session:
        recorder = DbCallRecorder(session)
        recorder(LLMCallRecord(purpose, "gemini", "gemini/gemini-3.8-flash", 1, 2, 3, outcome))  # type: ignore[arg-type]
        session.flush()

        row = session.scalars(select(LlmCall)).one()

        assert (row.purpose, row.outcome, row.prompt_tokens, row.latency_ms) == (
            purpose,
            outcome,
            1,
            3,
        )
        assert row.created_at is not None
        session.rollback()


def test_null_token_counts_are_stored(engine: Engine) -> None:
    with Session(engine) as session:
        DbCallRecorder(session)(
            LLMCallRecord("generate", "groq", "groq/m", None, None, 0, "timeout")
        )
        session.flush()

        row = session.scalars(select(LlmCall)).one()

        assert (row.prompt_tokens, row.completion_tokens) == (None, None)
        session.rollback()
