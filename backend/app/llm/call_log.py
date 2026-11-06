"""Write LLM call records to the `llm_calls` table (WBS-4.3, issue #20)."""

from sqlalchemy.orm import Session

from app.llm.client import LLMCallRecord
from app.models.support import LlmCall


class DbCallRecorder:
    """Adds one `llm_calls` row per LLM request to the session. Implements FR-28.

    The caller commits. `route_id` stays empty here; the generation endpoint (WBS-4.4) can set it
    once the route exists.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def __call__(self, record: LLMCallRecord) -> None:
        self._session.add(
            LlmCall(
                purpose=record.purpose,
                provider=record.provider,
                model=record.model,
                prompt_tokens=record.prompt_tokens,
                completion_tokens=record.completion_tokens,
                latency_ms=record.latency_ms,
                outcome=record.outcome,
            )
        )
