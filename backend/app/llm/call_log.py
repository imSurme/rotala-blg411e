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

    `route_id` stays empty: the route does not exist yet when its LLM calls are made. `ids` lists
    the stored rows in order, so that route generation can link them to the new draft in its own
    transaction (DatabaseSchema §3.4, WBS-4.4); use one recorder per generation.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory
        self.ids: list[int] = []

    def __call__(self, records: Sequence[LLMCallRecord]) -> None:
        if not records:
            return
        with self._session_factory() as session:
            rows = [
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
            session.add_all(rows)
            session.flush()  # the ids, without reloading the rows after the commit
            ids = [row.id for row in rows]
            session.commit()
        self.ids.extend(ids)
