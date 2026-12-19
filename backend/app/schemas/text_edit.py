"""A text edit as the API takes and answers it (WBS-6.2, #144; texts with Hikmet, WBS-6.3).

The request carries the traveler's sentence, the version it is based on (FR-63) and, when it
answers a clarification question, the earlier request and the question (Q-62): the server keeps
nothing between the two requests (BR-13). `language` is the language the traveler chose (CR-05,
#202): the questions and options, and the explanations of a regenerated route, are written in it.

The answer is 200 with a `status`:

- `applied`: the edited route as stored (the next version, BR-10), the changes made (FR-48) and
  notices about parts of the request that changed nothing or need a word;
- `unchanged`: nothing was changed; the notices say why (Q-84, Q-86, like Q-69);
- `clarification`: a question, with `options` the traveler can pick (FR-46, UC-05 A1, #83);
- `rejected`: an unsupported, unclear or unknown request, with the supported changes (FR-46).

Notices, reasons and changes are codes with their values, never texts: the frontend writes the
English texts and the FR-48 summary (WBS-6.3). A place is named by `place_id` and, when known,
`place_name` from the database, so the summary can name it without another request.
"""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.llm.edit_prompts import Clarification, RequestText
from app.schemas.admission_pricing import AdmissionPricingV1
from app.schemas.candidate import CategoryWeight
from app.schemas.llm_edit import ChangeType
from app.schemas.stored_route import StoredRoute
from app.schemas.trip import CategoryCode, Language, optional_in_typescript

NoticeCode = Literal[
    # The parser (WBS-6.1): parts of the sentence that change nothing (BR-13).
    "walking_limit_ignored",
    "place_already_in_route",
    "place_not_in_route",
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
]
RejectionReason = Literal[
    "unsupported", "not_understood", "unknown_place", "ambiguous_place", "days_out_of_range"
]


class TextEditRequest(BaseModel):
    """A traveler's edit request for one of their routes. Implements FR-44, FR-49 (CR-05),
    FR-63, NFR-12."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[StrictInt, Field(ge=1, description="The version the change is based on")]
    text: RequestText
    clarification: Clarification | None = None
    language: Annotated[
        Language,
        Field(
            description="The language of the questions and of new explanations (CR-05); "
            "English if left out",
            json_schema_extra=optional_in_typescript,
        ),
    ] = "en"


class TextEditChange(BaseModel):
    """One change the edit made (FR-48). Only the fields of its `type` are set:

    - `set_budget`: `budget_try`;
    - `set_day_count`: `day_count`;
    - `set_category_weight`: `category` and `weight` (0 none, 1 default, 2 more);
    - `set_max_walking`: `minutes`;
    - `add_place`: `place_id`, `place_name` and the `day` it is planned on;
    - `remove_place`: `place_id` and `place_name`.
    """

    type: ChangeType
    budget_try: Decimal | None = None
    day_count: int | None = None
    category: CategoryCode | None = None
    weight: CategoryWeight | None = None
    minutes: int | None = None
    place_id: int | None = None
    place_name: str | None = None
    day: int | None = None


class TextEditNotice(BaseModel):
    """A part of the request that changed nothing, or a word about the result (BR-13, Q-82 to
    Q-92). `minutes` only for `walking_limit_ignored`."""

    code: NoticeCode
    place_id: int | None = None
    place_name: str | None = None
    day: int | None = None
    category: CategoryCode | None = None
    minutes: int | None = None


class TextEditApplied(BaseModel):
    status: Literal["applied"] = "applied"
    route: StoredRoute
    changes: list[TextEditChange]
    notices: list[TextEditNotice]


class TextEditUnchanged(BaseModel):
    status: Literal["unchanged"] = "unchanged"
    notices: list[TextEditNotice]
    admission_pricing: AdmissionPricingV1 | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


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
    admission_pricing: AdmissionPricingV1 | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


TextEditResult = Annotated[
    TextEditApplied | TextEditUnchanged | TextEditClarification | TextEditRejected,
    Field(discriminator="status"),
]
