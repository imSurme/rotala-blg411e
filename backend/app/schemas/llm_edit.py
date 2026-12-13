"""What the LLM returns for a natural-language edit request (WBS-6.1, issue #56).

The LLM only writes down what the traveler asked for; it never computes or checks anything. A
relative amount ("200 TL less") stays relative, a place stays the name the traveler typed (plus
the ID when it is one of the route's places), and limits that need a specific reply to the
traveler (a walking limit above 20 minutes, a number of days outside 1-7, a day the trip does not
have, day 0 included) are not checked here, so that they reach the parser's BR-13 checks instead
of a retry.
"""

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.schemas.llm_route import PlaceId
from app.schemas.trip import CategoryCode  # defined once there (Q-56)

MAX_CHANGES = 8
MAX_QUESTION_LENGTH = 200
MAX_PLACE_TEXT_LENGTH = 100
# Choice buttons of a clarification question (#83, UI-05): few and short enough for one row.
MAX_OPTIONS = 5
MAX_OPTION_LENGTH = 40

# "none" = 0 (exclude), "default" = 1, "more" = 2 (`RouteConstraints.category_weights`); "less"
# depends on the route's saved weight, which the LLM does not see (Q-64).
WeightLevel = Literal["none", "less", "default", "more"]
PlaceText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_PLACE_TEXT_LENGTH)
]
Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)
]
Option = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_OPTION_LENGTH)
]
Amount = Annotated[Decimal, Field(max_digits=10, decimal_places=2)]


class _Change(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _exactly_one(a: object, b: object, names: str) -> None:
    if (a is None) == (b is None):
        raise ValueError(f"give exactly one of {names}")


class SetBudget(_Change):
    """New total budget in lira, or a change relative to the route's budget."""

    type: Literal["set_budget"]
    amount_try: Annotated[Amount, Field(gt=0)] | None = None
    change_try: Amount | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        _exactly_one(self.amount_try, self.change_try, "amount_try and change_try")
        if self.change_try == 0:
            raise ValueError("change_try must not be 0")
        return self


class SetCategoryWeight(_Change):
    type: Literal["set_category_weight"]
    category: CategoryCode
    level: WeightLevel


class SetMaxWalking(_Change):
    """Maximum walking time per leg in minutes (BR-11); above 20 is ignored by the parser."""

    type: Literal["set_max_walking"]
    minutes: Annotated[StrictInt, Field(ge=0)]


class SetDayCount(_Change):
    """New number of days, or a change relative to the route's number of days."""

    type: Literal["set_day_count"]
    days: StrictInt | None = None
    change: StrictInt | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        _exactly_one(self.days, self.change, "days and change")
        if self.change == 0:
            raise ValueError("change must not be 0")
        return self


class AddPlace(_Change):
    type: Literal["add_place"]
    place_name: PlaceText
    district: PlaceText | None = None
    place_id: PlaceId | None = None  # only one of the route's places
    day: StrictInt | None = None  # a day the trip does not have is the parser's question


class RemovePlace(_Change):
    """The parser resolves `place_name` (and `district`) against the route's places; a
    `place_id` does not decide which place is removed (#57 review).
    """

    type: Literal["remove_place"]
    place_name: PlaceText
    district: PlaceText | None = None
    place_id: PlaceId | None = None  # only one of the route's places


EditChange = Annotated[
    SetBudget | SetCategoryWeight | SetMaxWalking | SetDayCount | AddPlace | RemovePlace,
    Field(discriminator="type"),
]
ChangeType = Literal[
    "set_budget",
    "set_category_weight",
    "set_max_walking",
    "set_day_count",
    "add_place",
    "remove_place",
]


class LLMEditAnswer(BaseModel):
    """The LLM's answer: supported changes (FR-45), a clarification question, optionally with
    the answers the traveler can pick (#83, UI-05), or "unsupported" (FR-46). Implements NFR-14:
    nothing else can be expressed.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["changes", "clarify", "unsupported"]
    changes: list[EditChange] = Field(default_factory=list, max_length=MAX_CHANGES)
    question: Question | None = None
    options: list[Option] = Field(default_factory=list, max_length=MAX_OPTIONS)

    @model_validator(mode="after")
    def _check_kind(self) -> Self:
        if self.kind == "changes" and not self.changes:
            raise ValueError('kind "changes" needs at least one change')
        if self.kind != "changes" and self.changes:
            raise ValueError(f'kind "{self.kind}" must not have changes')
        if (self.kind == "clarify") != (self.question is not None):
            raise ValueError('a question is given exactly when kind is "clarify"')
        if self.kind != "clarify" and self.options:
            raise ValueError('options are given only when kind is "clarify"')
        return self
