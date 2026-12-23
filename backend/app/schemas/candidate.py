"""Pydantic schemas for candidate place selection and route constraints.

Implements T-04 (WBS-4.2, FR-22, FR-23, BR-01, BR-06, BR-11, BR-13, NFR-28, Q-56) and
DatabaseSchema.md §3.3 (`RouteConstraints`) & §3.7(c). Kept free of runtime settings
or database logic per CONTRIBUTING.md §3.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from app.schemas.llm_route import MAX_DAYS, PlaceId
from app.schemas.route import Label, Money
from app.schemas.trip import CategoryCode, TransportMode, VisitorType

DEFAULT_MAX_CANDIDATES = 60
DEFAULT_MAX_PER_DISTRICT = 20
DEFAULT_REFERENCE_RADIUS_METERS = 15000.0
MAX_WALKING_MINUTES = 20  # BR-11, BR-13: at most 20 minutes per leg

CategoryWeight = Annotated[StrictInt, Field(ge=0, le=2)]
TransitMode = Literal["SUBWAY", "LIGHT_RAIL", "TRAIN", "RAIL", "BUS", "FERRY"]

WeekdayName = Literal[
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

WEEKDAY_NAMES: tuple[WeekdayName, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


DEFAULT_MIDDAY_BREAK_MINUTES = 60
MIN_MIDDAY_BREAK_MINUTES = 15
MAX_MIDDAY_BREAK_MINUTES = 240
MAX_ACCOMMODATION_STOPS_PER_DAY = 2
MIN_DAY_START_MINUTE = 6 * 60  # 06:00
MAX_DAY_START_MINUTE = 14 * 60  # 14:00
MIN_DAY_END_MINUTE = 15 * 60  # 15:00
MAX_DAY_END_MINUTE = 24 * 60  # 24:00
MIN_DAY_WINDOW_SPAN = 180  # at least 3 hours between day start and day end
MIN_VISIT_OVERRIDE_MINUTES = 15
MAX_VISIT_OVERRIDE_MINUTES = 360
MIN_LUNCH_MINUTE = 10 * 60  # 10:00
MAX_LUNCH_MINUTE = 16 * 60  # 16:00
MIN_DINNER_MINUTE = 16 * 60  # 16:00
MAX_DINNER_MINUTE = 22 * 60  # 22:00
MIN_MEAL_GAP_MINUTES = 180  # at least 3 hours between lunch and dinner
MIN_MEAL_MINUTES = 15
MAX_MEAL_MINUTES = 180


class AccommodationStop(BaseModel):
    """A requested return to or break at the traveler's accommodation on a day (CR-16).

    `when = "end"` adds a return leg to the accommodation at the end of the day (0 min stay);
    `when = "midday"` inserts a rest break at the accommodation between visits (`minutes` 15-240).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    day: Annotated[StrictInt, Field(ge=1, le=MAX_DAYS)]
    when: Literal["midday", "end"]
    minutes: Annotated[StrictInt, Field(ge=0, le=MAX_MIDDAY_BREAK_MINUTES)] | None = None

    @model_validator(mode="after")
    def _normalize_minutes(self) -> Self:
        if self.when == "end":
            if self.minutes is None:
                object.__setattr__(self, "minutes", 0)
            elif self.minutes != 0:
                raise ValueError("end-of-day accommodation return must have 0 minutes")
        else:
            if self.minutes is None:
                object.__setattr__(self, "minutes", DEFAULT_MIDDAY_BREAK_MINUTES)
            elif self.minutes < MIN_MIDDAY_BREAK_MINUTES:
                raise ValueError(
                    f"midday accommodation break must be at least {MIN_MIDDAY_BREAK_MINUTES} "
                    "minutes"
                )
        return self


class DayHoursOverride(BaseModel):
    """Per-day touring window override stored in `routes.constraints` (CR-16)."""

    model_config = ConfigDict(extra="forbid")

    start_minute: (
        Annotated[StrictInt, Field(ge=MIN_DAY_START_MINUTE, le=MAX_DAY_START_MINUTE)] | None
    ) = None
    end_minute: Annotated[StrictInt, Field(ge=MIN_DAY_END_MINUTE, le=MAX_DAY_END_MINUTE)] | None = (
        None
    )

    @model_validator(mode="after")
    def _check_span(self) -> Self:
        if (
            self.start_minute is not None
            and self.end_minute is not None
            and self.end_minute - self.start_minute < MIN_DAY_WINDOW_SPAN
        ):
            raise ValueError(
                f"end_minute must be at least {MIN_DAY_WINDOW_SPAN} minutes after start_minute"
            )
        return self


class MealTimesOverride(BaseModel):
    """Per-day meal window / duration override stored in `routes.constraints` (CR-16)."""

    model_config = ConfigDict(extra="forbid")

    lunch_minute: Annotated[StrictInt, Field(ge=MIN_LUNCH_MINUTE, le=MAX_LUNCH_MINUTE)] | None = (
        None
    )
    dinner_minute: (
        Annotated[StrictInt, Field(ge=MIN_DINNER_MINUTE, le=MAX_DINNER_MINUTE)] | None
    ) = None
    meal_minutes: Annotated[StrictInt, Field(ge=MIN_MEAL_MINUTES, le=MAX_MEAL_MINUTES)] | None = (
        None
    )

    @model_validator(mode="after")
    def _check_gap(self) -> Self:
        if (
            self.lunch_minute is not None
            and self.dinner_minute is not None
            and self.dinner_minute - self.lunch_minute < MIN_MEAL_GAP_MINUTES
        ):
            raise ValueError(
                f"dinner_minute must be at least {MIN_MEAL_GAP_MINUTES} minutes after lunch_minute"
            )
        return self


class RouteConstraints(BaseModel):
    """Persistent route edits stored in `routes.constraints` (DatabaseSchema.md §3.3).

    Implements FR-22, FR-23, BR-06, BR-11, BR-13, and CR-16:
    - `category_weights`: keys are the eight category codes; values are `0` (exclude),
      `1` (default), or `2` (prefer).
    - `max_walking_minutes`: `0` to `20` minutes per leg (BR-11, BR-13).
    - `required_place_ids` and `removed_place_ids` must not overlap (BR-06).
    - `accommodation_stops`: requested midday breaks or end-of-day returns to the accommodation.
    - Unknown keys are rejected (`extra="forbid"`).
    """

    model_config = ConfigDict(extra="forbid")

    category_weights: dict[CategoryCode, CategoryWeight] = Field(default_factory=dict)
    max_walking_minutes: Annotated[StrictInt, Field(ge=0, le=MAX_WALKING_MINUTES)] | None = None
    required_place_ids: list[PlaceId] = Field(default_factory=list)
    removed_place_ids: list[PlaceId] = Field(default_factory=list)
    accommodation_stops: list[AccommodationStop] = Field(default_factory=list)
    day_start_minute: (
        Annotated[StrictInt, Field(ge=MIN_DAY_START_MINUTE, le=MAX_DAY_START_MINUTE)] | None
    ) = None
    day_end_minute: (
        Annotated[StrictInt, Field(ge=MIN_DAY_END_MINUTE, le=MAX_DAY_END_MINUTE)] | None
    ) = None
    lunch_minute: Annotated[StrictInt, Field(ge=MIN_LUNCH_MINUTE, le=MAX_LUNCH_MINUTE)] | None = (
        None
    )
    dinner_minute: (
        Annotated[StrictInt, Field(ge=MIN_DINNER_MINUTE, le=MAX_DINNER_MINUTE)] | None
    ) = None
    meal_minutes: Annotated[StrictInt, Field(ge=MIN_MEAL_MINUTES, le=MAX_MEAL_MINUTES)] | None = (
        None
    )
    visit_minutes_overrides: dict[
        PlaceId,
        Annotated[StrictInt, Field(ge=MIN_VISIT_OVERRIDE_MINUTES, le=MAX_VISIT_OVERRIDE_MINUTES)],
    ] = Field(default_factory=dict)
    day_hours_overrides: dict[Annotated[StrictInt, Field(ge=1, le=MAX_DAYS)], DayHoursOverride] = (
        Field(default_factory=dict)
    )
    meal_times_overrides: dict[
        Annotated[StrictInt, Field(ge=1, le=MAX_DAYS)], MealTimesOverride
    ] = Field(default_factory=dict)
    transport_mode: TransportMode | None = None
    transit_modes: list[TransitMode] = Field(default_factory=list, max_length=6)

    @field_validator("transit_modes", mode="after")
    @classmethod
    def _dedupe_transit_modes(cls, value: list[TransitMode]) -> list[TransitMode]:
        return list(dict.fromkeys(value))

    @field_validator(
        "visit_minutes_overrides", "day_hours_overrides", "meal_times_overrides", mode="before"
    )
    @classmethod
    def _parse_override_keys(cls, value: object) -> object:
        if isinstance(value, dict):
            parsed: dict[object, object] = {}
            for k, v in value.items():
                if isinstance(k, str) and k.isdigit():
                    parsed[int(k)] = v
                else:
                    parsed[k] = v
            return parsed
        return value

    @model_validator(mode="after")
    def _check_disjoint_place_lists(self) -> Self:
        overlap = sorted(set(self.required_place_ids) & set(self.removed_place_ids))
        if overlap:
            raise ValueError(
                f"required_place_ids and removed_place_ids must not overlap: {overlap}"
            )
        seen: set[tuple[int, str]] = set()
        for stop in self.accommodation_stops:
            key = (stop.day, stop.when)
            if key in seen:
                raise ValueError(f"duplicate accommodation stop on day {stop.day} ({stop.when})")
            seen.add(key)
        if (
            self.day_start_minute is not None
            and self.day_end_minute is not None
            and self.day_end_minute - self.day_start_minute < MIN_DAY_WINDOW_SPAN
        ):
            raise ValueError(
                f"day_end_minute must be at least {MIN_DAY_WINDOW_SPAN} minutes after "
                "day_start_minute"
            )
        if (
            self.lunch_minute is not None
            and self.dinner_minute is not None
            and self.dinner_minute - self.lunch_minute < MIN_MEAL_GAP_MINUTES
        ):
            raise ValueError(
                f"dinner_minute must be at least {MIN_MEAL_GAP_MINUTES} minutes after lunch_minute"
            )
        return self


class CandidateQueryParams(BaseModel):
    """Parameters controlling candidate place selection (WBS-4.2, FR-22, FR-23, BR-01)."""

    model_config = ConfigDict(extra="forbid")

    interests: list[CategoryCode] = Field(min_length=1)
    visitor_type: VisitorType = "foreign"
    accommodation_lon: Annotated[float, Field(ge=27.9, le=30.0)] | None = None
    accommodation_lat: Annotated[float, Field(ge=40.7, le=41.7)] | None = None
    constraints: RouteConstraints = Field(default_factory=RouteConstraints)
    max_candidates: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MAX_CANDIDATES
    max_per_district: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MAX_PER_DISTRICT
    reference_radius_meters: Annotated[float, Field(gt=0.0)] = DEFAULT_REFERENCE_RADIUS_METERS
    exclude_islands: bool = True
    eur_try_rate: Annotated[Decimal, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _validate_params(self) -> Self:
        if (self.accommodation_lon is None) != (self.accommodation_lat is None):
            raise ValueError("accommodation_lon and accommodation_lat must be provided together")
        return self


class CandidatePlace(BaseModel):
    """A candidate place returned by WBS-4.2 (FR-22, FR-23, BR-01, NFR-28)."""

    model_config = ConfigDict(extra="forbid")

    id: PlaceId
    name: Label
    name_en: Label | None = None
    description: str | None = None
    category_code: CategoryCode
    extra_categories: list[CategoryCode] = Field(default_factory=list)
    district: Label
    closed_weekdays: list[WeekdayName] = Field(default_factory=list)
    lat: float = Field(ge=40.7, le=41.7)
    lon: float = Field(ge=27.9, le=30.0)
    visit_minutes: Annotated[StrictInt, Field(gt=0)]
    estimated_fee_try: Money | None = None  # None = unknown, 0.00 = free
    fee_status: Literal["verified", "osm", "default", "synthetic", "unknown"] = "unknown"
    hours_status: Literal["verified", "osm", "default", "unknown"] = "unknown"
    opening_hours_raw: str | None = None
    popularity_score: float = Field(ge=0.0, le=1.0)
    distance_meters: float | None = Field(default=None, ge=0.0)
    is_required: bool = False
    score: float = Field(ge=0.0)

    @property
    def place_id(self) -> int:
        """Alias matching `PromptCandidate.place_id` in WBS-4.3 (FR-24)."""
        return self.id

    @property
    def main_category(self) -> CategoryCode:
        """Alias matching `PromptCandidate.main_category` in WBS-4.3 (FR-24)."""
        return self.category_code
