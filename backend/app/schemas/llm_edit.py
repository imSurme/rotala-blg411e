"""What the LLM returns for a natural-language edit or assistant chat message (WBS-6.1, CR-16).

The LLM only writes down what the traveler asked for or replies conversationally using the
grounded route, DB candidate and weather context provided by the backend. It never invents
places, opening hours or entry fees (NFR-27). Relative amounts ("200 TL less") stay relative,
named places stay the name the traveler typed (plus the ID when it is one of the route's places
or grounded DB candidates), and limits that need a specific reply (walking > 20 min, days
outside 1-7, day out of range) reach the parser's BR-13 checks instead of triggering a retry.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.schemas.candidate import TransitMode
from app.schemas.llm_route import PlaceId
from app.schemas.trip import BudgetLevel, CategoryCode, Pace, TransportMode, VisitorType

MAX_CHANGES = 8
MAX_QUESTION_LENGTH = 200
MAX_REPLY_LENGTH = 800
MAX_PLACE_TEXT_LENGTH = 100
MAX_SUGGESTED_PLACES = 4
# Choice buttons of a clarification or follow-up reply (#83, UI-05): few and short enough for a row.
MAX_OPTIONS = 5
MAX_OPTION_LENGTH = 40

# "none" = 0 (exclude), "default" = 1, "more" = 2 (`RouteConstraints.category_weights`); "less"
# depends on the route's saved weight, which the parser checks (Q-64).
WeightLevel = Literal["none", "less", "default", "more"]
PositionHint = Literal["start", "end"]
AccommodationWhen = Literal["midday", "end"]


def _no_nul(text: str) -> str:
    if "\x00" in text:
        raise PydanticCustomError("string_contains_nul", "The text cannot contain a NUL character")
    return text


PlaceText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_PLACE_TEXT_LENGTH),
    AfterValidator(_no_nul),
]
Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH),
    AfterValidator(_no_nul),
]
ReplyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REPLY_LENGTH),
    AfterValidator(_no_nul),
]
Option = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_OPTION_LENGTH),
    AfterValidator(_no_nul),
]
Amount = Annotated[Decimal, Field(max_digits=10, decimal_places=2)]

_CLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def _clock_time(text: str) -> str:
    match = _CLOCK_RE.match(text.strip())
    if match is None:
        raise ValueError('time must be in 24-hour "HH:MM" format (00:00 to 24:00)')
    hour, minute = int(match.group(1)), int(match.group(2))
    if (hour == 24 and minute == 0) or (0 <= hour <= 23 and 0 <= minute <= 59):
        return f"{hour:02d}:{minute:02d}"
    raise ValueError('time must be in 24-hour "HH:MM" format (00:00 to 24:00)')


ClockTime = Annotated[str, AfterValidator(_clock_time)]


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
    place_id: PlaceId | None = None  # only a route or grounded candidate place
    day: StrictInt | None = None  # a day the trip does not have is the parser's question


class RemovePlace(_Change):
    """The parser resolves `place_name` (and `district`) against the route's places; a
    `place_id` does not decide which place is removed (#57 review).
    """

    type: Literal["remove_place"]
    place_name: PlaceText
    district: PlaceText | None = None
    place_id: PlaceId | None = None  # only one of the route's places


class MovePlace(_Change):
    """Move a visit in the route to another day or to the start/end of a day (CR-16)."""

    type: Literal["move_place"]
    place_name: PlaceText
    district: PlaceText | None = None
    place_id: PlaceId | None = None  # only one of the route's places
    target_day: StrictInt
    position: PositionHint | None = None


class SwapDays(_Change):
    """Swap all visits of two days in the route (CR-16)."""

    type: Literal["swap_days"]
    day_a: StrictInt
    day_b: StrictInt


class ReplacePlace(_Change):
    """Replace a visit in the route with another place from the database (CR-16)."""

    type: Literal["replace_place"]
    remove_place_name: PlaceText
    remove_district: PlaceText | None = None
    remove_place_id: PlaceId | None = None
    add_place_name: PlaceText | None = None
    add_district: PlaceText | None = None
    add_place_id: PlaceId | None = None
    category: CategoryCode | None = None
    indoor: bool | None = None


class SetPace(_Change):
    """Change the trip pace: relaxed, normal or intensive (CR-16)."""

    type: Literal["set_pace"]
    pace: Pace


class SetBudgetLevel(_Change):
    """Change the meal/transport budget tier: economy, mid_range or high (CR-16)."""

    type: Literal["set_budget_level"]
    budget_level: BudgetLevel


class SetAccommodationStop(_Change):
    """Add or remove a midday break or end-of-day return to the accommodation (CR-16)."""

    type: Literal["set_accommodation_stop"]
    enabled: bool
    when: AccommodationWhen = "end"
    day: StrictInt | None = None  # None = every day of the trip
    minutes: StrictInt | None = None  # optional rest duration for midday (15-240, default 60)


class SetDayHours(_Change):
    """Change the daily touring window start and/or end time (all days or one day, CR-16)."""

    type: Literal["set_day_hours"]
    day: StrictInt | None = None  # None = every day of the trip
    start_time: ClockTime | None = None
    end_time: ClockTime | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.start_time is None and self.end_time is None:
            raise ValueError("give at least one of start_time or end_time")
        return self


class SetVisitDuration(_Change):
    """Override how long to stay at a visit already in the route (CR-16)."""

    type: Literal["set_visit_duration"]
    place_name: PlaceText
    district: PlaceText | None = None
    place_id: PlaceId | None = None  # only one of the route's places
    minutes: Annotated[StrictInt, Field(gt=0)]


class SetVisitorType(_Change):
    """Change the entry-fee visitor type: foreign or citizen (CR-16)."""

    type: Literal["set_visitor_type"]
    visitor_type: VisitorType


class SetStartDate(_Change):
    """Change the trip start date to an ISO date or shift it by a number of days (CR-16)."""

    type: Literal["set_start_date"]
    start_date: date | None = None
    shift_days: StrictInt | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        _exactly_one(self.start_date, self.shift_days, "start_date and shift_days")
        if self.shift_days == 0:
            raise ValueError("shift_days must not be 0")
        return self


class SetTransitModes(_Change):
    """Filter preferred public transport modes and/or switch between driving and transit (CR-16).
    Empty `modes` resets transit mode filters to all modes allowed.
    """

    type: Literal["set_transit_modes"]
    modes: list[TransitMode] = Field(default_factory=list, max_length=6)
    transport_mode: TransportMode | None = None


class SetMealTimes(_Change):
    """Change preferred lunch/dinner target times or meal break duration (all days or one day,
    CR-16)."""

    type: Literal["set_meal_times"]
    day: StrictInt | None = None  # None = every day of the trip
    lunch_time: ClockTime | None = None
    dinner_time: ClockTime | None = None
    meal_minutes: Annotated[StrictInt, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.lunch_time is None and self.dinner_time is None and self.meal_minutes is None:
            raise ValueError("give at least one of lunch_time, dinner_time or meal_minutes")
        return self


EditChange = Annotated[
    SetBudget
    | SetCategoryWeight
    | SetMaxWalking
    | SetDayCount
    | AddPlace
    | RemovePlace
    | MovePlace
    | SwapDays
    | ReplacePlace
    | SetPace
    | SetBudgetLevel
    | SetAccommodationStop
    | SetDayHours
    | SetVisitDuration
    | SetVisitorType
    | SetStartDate
    | SetTransitModes
    | SetMealTimes,
    Field(discriminator="type"),
]
ChangeType = Literal[
    "set_budget",
    "set_category_weight",
    "set_max_walking",
    "set_day_count",
    "add_place",
    "remove_place",
    "move_place",
    "swap_days",
    "replace_place",
    "set_pace",
    "set_budget_level",
    "set_accommodation_stop",
    "set_day_hours",
    "set_visit_duration",
    "set_visitor_type",
    "set_start_date",
    "set_transit_modes",
    "set_meal_times",
]


class LLMEditAnswer(BaseModel):
    """The LLM's answer: supported changes (FR-45, CR-16), a grounded conversational reply,
    a clarification question with optional choice buttons (#83, UI-05), a 1-hop Istanbul area
    lookup (`lookup_area`, CR-16), or "unsupported" (FR-46).
    Implements NFR-14 and NFR-27: nothing outside these shapes can be expressed.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["changes", "reply", "clarify", "lookup_area", "unsupported"]
    changes: list[EditChange] = Field(default_factory=list, max_length=MAX_CHANGES)
    reply: ReplyText | None = None
    suggested_place_ids: list[PlaceId] = Field(
        default_factory=list, max_length=MAX_SUGGESTED_PLACES
    )
    question: Question | None = None
    options: list[Option] = Field(default_factory=list, max_length=MAX_OPTIONS)
    area_name: PlaceText | None = None
    lat: Annotated[float, Field(allow_inf_nan=False)] | None = None
    lon: Annotated[float, Field(allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> Self:
        if self.kind == "changes" and not self.changes:
            raise ValueError('kind "changes" needs at least one change')
        if self.kind != "changes" and self.changes:
            raise ValueError(f'kind "{self.kind}" must not have changes')
        if self.kind == "reply" and self.reply is None:
            raise ValueError('kind "reply" needs a reply text')
        if self.kind in ("clarify", "lookup_area", "unsupported") and self.reply is not None:
            raise ValueError(f'kind "{self.kind}" must not have a reply')
        if self.kind != "reply" and self.suggested_place_ids:
            raise ValueError('suggested_place_ids are given only when kind is "reply"')
        if (self.kind == "clarify") != (self.question is not None):
            raise ValueError('a question is given exactly when kind is "clarify"')
        if self.kind not in ("clarify", "reply") and self.options:
            raise ValueError('options are given only when kind is "clarify" or "reply"')
        has_area = self.area_name is not None or self.lat is not None or self.lon is not None
        if self.kind == "lookup_area":
            if self.area_name is None or self.lat is None or self.lon is None:
                raise ValueError('kind "lookup_area" requires area_name, lat and lon')
        elif has_area:
            raise ValueError('area_name, lat and lon are given only when kind is "lookup_area"')
        return self
