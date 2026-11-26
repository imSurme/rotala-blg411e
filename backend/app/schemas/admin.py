"""Bodies of the administrator endpoints (WBS-2.2, issue #23).

The LLM usage holds numbers only, as `llm_calls` does: no user, route, prompt or answer (NFR-15).
A place's mark holds when an administrator deactivated it, never who did (data minimization).
Times are shown in Istanbul time (NFR-28).
"""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool

from app.core.clock import ISTANBUL

IstanbulTime = Annotated[datetime, AfterValidator(lambda moment: moment.astimezone(ISTANBUL))]


class PlaceActiveChange(BaseModel):
    """The body of PATCH /admin/places/{place_id}: only the active state changes (FR-65).

    `is_active` must be a JSON boolean; unknown fields are rejected (NFR-12).
    """

    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool


class AdminPlace(BaseModel):
    """A place after an administrator's change. Implements FR-65 (Q-34)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    is_active: bool
    deactivated_by_admin_at: IstanbulTime | None


class DeactivatedPlace(BaseModel):
    """A place an administrator deactivated, as listed for them. Implements FR-65 (Q-48)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category_code: str
    deactivated_by_admin_at: IstanbulTime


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
