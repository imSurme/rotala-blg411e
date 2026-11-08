"""Pydantic schemas for candidate place selection and route constraints.

Implements T-04 (WBS-4.2, FR-22, FR-23, BR-01) and DatabaseSchema.md §3.3 (`RouteConstraints`)
& §3.7(c).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from app.core.config import get_settings
from app.schemas.llm_route import PlaceId
from app.schemas.route import Label, Money

DEFAULT_EUR_TRY_RATE = Decimal(str(get_settings().eur_try_rate))
DEFAULT_INITIAL_RADIUS_METERS = 5000.0
DEFAULT_EXPANDED_RADIUS_METERS = 15000.0
DEFAULT_MIN_CANDIDATES = 30
DEFAULT_MAX_CANDIDATES = 60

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


class RouteConstraints(BaseModel):
    """Persistent route edits stored in `routes.constraints` (DatabaseSchema.md §3.3).

    Unknown keys are rejected (`extra="forbid"`) per DatabaseSchema.md §3.3.
    """

    model_config = ConfigDict(extra="forbid")

    category_weights: dict[str, float] = Field(default_factory=dict)
    max_walking_minutes: Annotated[StrictInt, Field(ge=0)] | None = None
    required_place_ids: list[PlaceId] = Field(default_factory=list)
    removed_place_ids: list[PlaceId] = Field(default_factory=list)


class CandidateQueryParams(BaseModel):
    """Parameters controlling candidate place selection (Implements T-04, WBS-4.2)."""

    model_config = ConfigDict(extra="forbid")

    interests: list[str] = Field(min_length=1)
    visitor_type: Literal["foreign", "citizen"] = "foreign"
    accommodation_lon: Annotated[float, Field(ge=27.9, le=30.0)] | None = None
    accommodation_lat: Annotated[float, Field(ge=40.7, le=41.7)] | None = None
    constraints: RouteConstraints = Field(default_factory=RouteConstraints)
    min_candidates: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MIN_CANDIDATES
    max_candidates: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MAX_CANDIDATES
    initial_radius_meters: Annotated[float, Field(gt=0.0)] = DEFAULT_INITIAL_RADIUS_METERS
    expanded_radius_meters: Annotated[float, Field(gt=0.0)] = DEFAULT_EXPANDED_RADIUS_METERS
    expand_radius_if_needed: bool = True
    exclude_islands: bool = True
    eur_try_rate: Annotated[Decimal, Field(gt=0)] = DEFAULT_EUR_TRY_RATE

    @model_validator(mode="after")
    def _validate_params(self) -> Self:
        if (self.accommodation_lon is None) != (self.accommodation_lat is None):
            raise ValueError("accommodation_lon and accommodation_lat must be provided together")
        if self.min_candidates > self.max_candidates:
            raise ValueError("min_candidates cannot exceed max_candidates")
        if self.expanded_radius_meters < self.initial_radius_meters:
            raise ValueError("expanded_radius_meters must be >= initial_radius_meters")
        return self


class CandidatePlace(BaseModel):
    """A candidate place returned by WBS-4.2 for LLM route generation (WBS-4.3 / WBS-4.4)."""

    model_config = ConfigDict(extra="forbid")

    id: PlaceId
    name: Label
    name_en: Label | None = None
    description: str | None = None
    category_code: str
    extra_categories: list[str] = Field(default_factory=list)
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
        """Alias matching `PromptCandidate.place_id` in WBS-4.3."""
        return self.id

    @property
    def main_category(self) -> str:
        """Alias matching `PromptCandidate.main_category` in WBS-4.3."""
        return self.category_code
