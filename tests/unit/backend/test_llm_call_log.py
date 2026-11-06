"""WBS-4.3 (issue #20): LLM call records become `llm_calls` rows (FR-28)."""

from typing import Any

from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMCallRecord
from app.models.support import LlmCall


class FakeSession:
    def __init__(self) -> None:
        self.added: list[Any] = []

    def add(self, row: Any) -> None:
        self.added.append(row)


def test_each_record_adds_one_row() -> None:
    session = FakeSession()
    recorder = DbCallRecorder(session)  # type: ignore[arg-type]

    recorder(LLMCallRecord("generate", "gemini", "gemini/m", 120, 40, 1500, "rate_limited"))
    recorder(LLMCallRecord("generate", "groq", "groq/m", None, None, 900, "ok"))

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
