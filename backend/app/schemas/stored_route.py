"""Stored routes as the API answers them, the title change and a visit's details (#71, #115).

A stored route is built from its rows, not checked against the trip request, because a saved
trip may start in the past. `route` is the agreed route format of app.schemas.route (WBS-4.1),
unchanged. `places` names every visited place, active or not, so the route view and the map work
on any device (UC-07 step 6). The trip's `constraints` stay internal. `transport_try` and
`day_totals` follow from the stored stops and total (FR-54), so the page adds no amounts itself.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, StringConstraints
from pydantic_core import PydanticCustomError

from app.schemas.route import Money, Route
from app.schemas.trip import BudgetLevel, CategoryCode, Pace, VisitorType

HoursStatus = Literal["verified", "osm", "default", "unknown"]  # places.hours_status

MAX_TITLE_LENGTH = 200  # routes.title, BR-09

RouteStatus = Literal["draft", "saved"]


def _no_nul(title: str) -> str:
    # PostgreSQL text cannot hold U+0000; without this check it would be a 500, not a 422.
    if "\x00" in title:
        raise PydanticCustomError("string_contains_nul", "The title cannot contain a NUL character")
    return title


Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH),
    AfterValidator(_no_nul),
]


class RouteSummary(BaseModel):
    """One row of "My routes", with the version a rename or deletion from the list sends."""

    id: uuid.UUID
    title: str | None
    start_date: date
    day_count: int
    updated_at: datetime
    version: int


class MyRoutes(BaseModel):
    """The traveler's saved routes and drafts, each most recently changed first (FR-60)."""

    saved: list[RouteSummary]
    drafts: list[RouteSummary]


class StoredAccommodation(BaseModel):
    """The accommodation's point; a point picked on the map may have no name."""

    name: str | None
    lat: float
    lon: float


class StoredTrip(BaseModel):
    """The trip request the route was generated from, as stored with the route."""

    start_date: date
    day_count: int
    budget_try: Money
    budget_level: BudgetLevel
    pace: Pace
    visitor_type: VisitorType
    interests: list[CategoryCode]
    accommodation: StoredAccommodation | None


class StoredPlace(BaseModel):
    """A place visited in the route, with its current state (FR-60, FR-65)."""

    name: str
    name_en: str | None
    category_code: CategoryCode
    lat: float
    lon: float
    is_active: bool


class DayTotal(BaseModel):
    """One day's transport estimate and cost (FR-54)."""

    day_number: int
    transport_try: Money = Field(description="The day's share of the route's transport estimate")
    cost_try: Money = Field(
        description="The day's known fees and meals plus its transport; with an unknown fee a "
        "lower bound, like the route's total (FR-35)"
    )


class StoredRoute(BaseModel):
    """A route as stored, plus a warning for each visit of a place that is no longer active."""

    id: uuid.UUID
    status: RouteStatus
    title: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    trip: StoredTrip
    route: Route
    places: dict[int, StoredPlace] = Field(description="The visited places by `place_id`")
    transport_try: Money = Field(
        description="The route's transport estimate: `total_cost_try` minus the stops' known "
        "costs (FR-35)"
    )
    day_totals: list[DayTotal] = Field(
        description="Per day, in day order: transport estimate and cost; the costs add up to "
        "`total_cost_try` (FR-54, NFR-28)"
    )


class TitleChange(BaseModel):
    """Save a draft under a title, or rename a saved route. Implements FR-59, FR-61 and BR-09."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[StrictInt, Field(ge=1, description="The version the change is based on")]
    title: Title


class HoursInterval(BaseModel):
    """One opening interval; minutes after midnight, Istanbul time, above 1440 past midnight."""

    opens_minute: int
    closes_minute: int
    last_entry_minute: int | None


class HoursOnDate(BaseModel):
    """A place's opening hours on the visit date and what they mean for the visit (FR-34)."""

    status: HoursStatus = Field(
        description="`verified` or `osm`; `default` (the category's) and `unknown` hours get "
        '"Check the opening hours before you go"'
    )
    source_url: str | None = Field(description="Where the hours were checked, for `verified`")
    checked_at: date | None
    intervals: list[HoursInterval] = Field(
        description="The intervals of that weekday valid on that date, by opening time; empty "
        "when the place is closed that day or its hours are unknown. An interval of the day "
        "before that runs past midnight belongs to that day (BR-02) and is not repeated here, "
        "though `visit_status` counts it for a visit before it closes"
    )
    visit_status: Literal["open", "closed", "unknown"] = Field(
        description="The planned visit on that date by BR-02; unknown is never closed"
    )


class CurrentFee(BaseModel):
    """The place's fee for the route's visitor type today (BR-01), with where it comes from."""

    amount_try: Money | None = Field(description="In lira; null when the fee is unknown, never 0")
    synthetic: bool = Field(description='Shown with the label "synthetic" (R3)')
    assumed_free: bool = Field(
        description="Free by the category's default, not by a published fee (Q-53)"
    )
    source_url: str | None = Field(description="The page the fee was taken from")
    checked_at: date | None


class VisitDetails(BaseModel):
    """A visit of a route with its place's details. Implements FR-55 (UI-04)."""

    place_id: int
    day_number: int
    position: int
    date: date
    arrival_minute: int
    departure_minute: int
    planned_cost_try: Money | None = Field(
        description="The cost the visit was planned with (BR-01); null when the fee was unknown"
    )
    address: str | None
    website: str | None = Field(description="An `http(s)://` link")
    hours: HoursOnDate
    current_fee: CurrentFee
