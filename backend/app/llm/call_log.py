"""Write LLM call records to the `llm_calls` table (WBS-4.3, issue #20)."""

from collections.abc import Callable, Sequence

from sqlalchemy.orm import Session

from app.llm.client import LLMCallRecord
from app.models.support import LlmCall


class DbCallRecorder:
    """Stores the records of one attempt as `llm_calls` rows. Implements FR-28 (and NFR-26).

    Each call opens its own short session and commits once, independent of the caller's session:
    the calls of a generation that fails later, and whose session is rolled back, stay in the log
    (PR #21 review). Pass a session factory, e.g. `app.db.session.get_sessionmaker()`.

    `route_id` stays empty: the route does not exist yet when its LLM calls are made.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def __call__(self, records: Sequence[LLMCallRecord]) -> None:
        if not records:
            return
        with self._session_factory() as session:
            session.add_all(
                [
                    LlmCall(
                        purpose=record.purpose,
                        provider=record.provider,
                        model=record.model,
                        prompt_tokens=record.prompt_tokens,
                        completion_tokens=record.completion_tokens,
                        latency_ms=record.latency_ms,
                        outcome=record.outcome,
                    )
                    for record in records
                ]
            )
            session.commit()
