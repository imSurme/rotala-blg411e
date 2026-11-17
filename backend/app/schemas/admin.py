"""Response bodies of the administrator endpoints (WBS-2.2, issue #23).

The LLM usage holds numbers only, as `llm_calls` does: no user, route, prompt or answer (NFR-15).
"""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class LlmUsageByProvider(BaseModel):
    """The calls of one provider with one outcome on one day."""

    provider: str
    outcome: str
    requests: int
    prompt_tokens: int
    completion_tokens: int


class LlmUsageDay(BaseModel):
    """One Istanbul day: its totals and their split by provider and outcome."""

    date: date
    requests: int
    prompt_tokens: int
    completion_tokens: int
    by_provider: list[LlmUsageByProvider]


class LlmUsageReport(BaseModel):
    """The LLM usage of every Istanbul day from `from` to `to`. Implements FR-66 (Q-49)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date
    days: list[LlmUsageDay]
