"""A text edit or assistant chat message as the API takes and answers it (WBS-6.2, CR-16).

The request carries the traveler's message, the version it is based on (FR-63), optional recent
conversation `history` (masked before every LLM call, never stored in the database, NFR-15) and,
when answering a clarification question, the earlier request and question (Q-62). `language` is
the language the traveler chose (CR-05, #202).

The answer is 200 with a `status`:

- `applied`: the edited route as stored (the next version, BR-10), the changes made (FR-48),
  notices, and an optional conversational `reply`;
- `unchanged`: nothing was changed; the notices say why, with an optional `reply`;
- `reply`: a grounded conversational reply (Q&A, weather, Istanbul tips, or DB-verified place
  suggestions with `suggested_places` and quick-reply `options`), leaving the route unchanged;
- `clarification`: a question, with `options` the traveler can pick (FR-46, UC-05 A1, #83);
- `rejected`: an unsupported, unclear or unknown request, with the supported changes (FR-46).
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.llm.edit_prompts import MAX_HISTORY_TURNS, ChatTurn, Clarification, RequestText
from app.schemas.candidate import CategoryWeight, TransitMode
from app.schemas.llm_edit import AccommodationWhen, ChangeType
from app.schemas.llm_route import MAX_DAYS
from app.schemas.route import Money
from app.schemas.stored_route import StoredRoute
from app.schemas.trip import (
    BudgetLevel,
    CategoryCode,
    Language,
    Pace,
    TransportMode,
    VisitorType,
    optional_in_typescript,
)

NoticeCode = Literal[
    # The parser (WBS-6.1, CR-16): parts of the sentence that change nothing (BR-13).
    "walking_limit_ignored",
    "place_already_in_route",
    "place_not_in_route",
    "place_already_on_day",
    "same_day_swap_ignored",
    "no_accommodation",
    "no_replacement_found",
    "day_hours_out_of_range",
    "visit_duration_out_of_range",
    "start_date_in_past",
    "meal_times_out_of_range",
    # Applying the edit (WBS-6.2, `app.text_edits.apply.NoticeCode`).
    "category_not_an_interest",
    "last_visit_of_day",
    "day_full",
    "route_full",
    "required_place_unavailable",
    "day_does_not_fit",
    "gaps_not_filled",
    "too_few_places",
    "required_places_do_not_fit",
    "place_moved_to_another_day",  # Q-91: `day` is the day the place ended on
    # Warnings the edit caused (FR-42, CR-16), compared in code, never from the LLM.
    "budget_exceeded",  # by `amount_try`
    "day_overloaded",
    "day_window_exceeded",
    "place_closed",
]
ClarificationReason = Literal[
    "llm",
    "ambiguous_place",
    "contradiction",
    "all_interests_excluded",
    "category_level",
    "day_out_of_range",
    "budget_not_positive",
    "budget_too_high",
    "schedule_conflict",
]
RejectionReason = Literal[
    "unsupported", "not_understood", "unknown_place", "ambiguous_place", "days_out_of_range"
]


class TextEditRequest(BaseModel):
    """A traveler's chat/edit request for one of their routes. Implements FR-44, FR-49, FR-63,
    NFR-12, CR-16."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[StrictInt, Field(ge=1, description="The version the change is based on")]
    text: RequestText
    clarification: Clarification | None = None
    history: Annotated[
        list[ChatTurn],
        Field(
            description=(
                "Recent chat turns from the current route session (at most 8, never stored)"
            ),
            max_length=MAX_HISTORY_TURNS,
            json_schema_extra=optional_in_typescript,
        ),
    ] = []
    active_day: Annotated[
        StrictInt | None,
        Field(
            ge=1,
            le=MAX_DAYS,
            description=(
                "Day tab currently viewed by the traveler (1..day_count), so 'today' / 'bugün' "
                "refers to this day"
            ),
            json_schema_extra=optional_in_typescript,
        ),
    ] = None
    language: Annotated[
        Language,
        Field(
            description="The language of replies, questions and new explanations (CR-05, CR-16); "
            "English if left out",
            json_schema_extra=optional_in_typescript,
        ),
    ] = "en"


class TextEditUndo(BaseModel):
    """Take back the last assistant edit (CR-16)."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[StrictInt, Field(ge=1, description="The version the edit made")]


class SuggestedPlace(BaseModel):
    """A verified place from our database suggested during conversation (NFR-27, CR-16)."""

    place_id: int
    name: str
    name_en: str | None = None
    category_code: CategoryCode
    district: str


class TextEditChange(BaseModel):
    """One change the edit made (FR-48, CR-16). Only the fields of its `type` are set."""

    type: ChangeType
    budget_try: Decimal | None = None
    day_count: int | None = None
    category: CategoryCode | None = None
    weight: CategoryWeight | None = None
    minutes: int | None = None
    place_id: int | None = None
    place_name: str | None = None
    day: int | None = None
    other_day: int | None = None
    replaced_place_id: int | None = None
    replaced_place_name: str | None = None
    pace: Pace | None = None
    budget_level: BudgetLevel | None = None
    accommodation_when: AccommodationWhen | None = None
    accommodation_enabled: bool | None = None
    start_time: str | None = None
    end_time: str | None = None
    visitor_type: VisitorType | None = None
    start_date: date | None = None
    transport_mode: TransportMode | None = None
    transit_modes: list[TransitMode] | None = None
    lunch_time: str | None = None
    dinner_time: str | None = None


class TextEditNotice(BaseModel):
    """A part of the request that changed nothing, or a word about the result (BR-13, CR-16)."""

    code: NoticeCode
    place_id: int | None = None
    place_name: str | None = None
    day: int | None = None
    category: CategoryCode | None = None
    minutes: int | None = None
    amount_try: Money | None = Field(
        default=None, description="`budget_exceeded`: the planned costs above the budget"
    )
    at_least: bool | None = Field(
        default=None, description="`amount_try` is a lower bound: a fee is unknown (FR-35)"
    )


class TextEditApplied(BaseModel):
    status: Literal["applied"] = "applied"
    route: StoredRoute
    changes: list[TextEditChange]
    notices: list[TextEditNotice]
    reply: str | None = None


class TextEditUnchanged(BaseModel):
    status: Literal["unchanged"] = "unchanged"
    notices: list[TextEditNotice]
    reply: str | None = None


class TextEditReply(BaseModel):
    """A grounded conversational reply that leaves the route unchanged (CR-16, NFR-27)."""

    status: Literal["reply"] = "reply"
    reply: str
    suggested_places: list[SuggestedPlace] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)


class TextEditClarification(BaseModel):
    """Send the question back with the answer as `clarification` (Q-62); an option's label is
    sent as the answer's text."""

    status: Literal["clarification"] = "clarification"
    reason: ClarificationReason
    question: str
    options: list[str]


class TextEditRejected(BaseModel):
    """`place_name` for `unknown_place` and `ambiguous_place`, which offer the place search."""

    status: Literal["rejected"] = "rejected"
    reason: RejectionReason
    place_name: str | None = None
    supported_changes: list[ChangeType]


TextEditResult = Annotated[
    TextEditApplied | TextEditUnchanged | TextEditReply | TextEditClarification | TextEditRejected,
    Field(discriminator="status"),
]
