"""Stored routes as the API answers them, the title change and a visit's details (#71, #115).

A stored route is built from its rows, not checked against the trip request, because a saved
trip may start in the past. `route` is the agreed route format of app.schemas.route (WBS-4.1),
unchanged. `places` names every visited place, active or not, so the route view and the map work
on any device (UC-07 step 6), and the places a warning names without a stop (FR-41). The trip's
`constraints` stay internal. `transport_try` and `day_totals` follow from the stored stops and
total (FR-54), so the page adds no amounts itself.
A title needs a visible character: one of only zero-width or other invisible characters would
show as an empty title in "My routes" (BR-09, #72 review).
"""

import unicodedata
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, StringConstraints
from pydantic_core import PydanticCustomError

from app.schemas.candidate import DayHoursOverride, MealTimesOverride, TransitMode
from app.schemas.route import Money, Route
from app.schemas.trip import (
    BudgetLevel,
    CategoryCode,
    Language,
    Pace,
    TransportMode,
    VisitorType,
    optional_in_typescript,
)

HoursStatus = Literal["verified", "osm", "default", "unknown"]  # places.hours_status

MAX_TITLE_LENGTH = 200  # routes.title, BR-09

RouteStatus = Literal["draft", "saved"]


def _no_nul(title: str) -> str:
    # PostgreSQL text cannot hold U+0000; without this check it would be a 500, not a 422.
    if "\x00" in title:
        raise PydanticCustomError("string_contains_nul", "The title cannot contain a NUL character")
    return title


# Unicode's Default_Ignorable_Code_Point (DerivedCoreProperties.txt): characters a renderer shows
# as nothing when it does not support them, e.g. U+200B, U+FEFF, the Hangul fillers and the
# variation selectors.
_DEFAULT_IGNORABLE = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)

# Other format characters (Cf) are layout controls that show nothing (e.g. the interlinear
# annotation characters U+FFF9 to U+FFFB), except Unicode's Prepended_Concatenation_Mark
# (PropList.txt), such as U+0601 ARABIC SIGN SANAH, which are meant to be shown.
_PREPENDED_CONCATENATION_MARKS = frozenset(
    "\u0600\u0601\u0602\u0603\u0604\u0605\u06dd\u070f\u0890\u0891\u08e2\U000110bd\U000110cd"
)

# Characters that show as blank or have no glyph of their own: BRAILLE PATTERN BLANK, the Egyptian
# hieroglyph mirror control and full and half blanks, the Khitan small script filler and MUSICAL
# SYMBOL NULL NOTEHEAD (all so described by Unicode), and OBJECT REPLACEMENT CHARACTER, a
# placeholder that browsers show as nothing.
_BLANK_GLYPHS = frozenset(
    {"\u2800", "\U00013440", "\U00013441", "\U00013442", "\U00016fe4", "\U0001d159", "\ufffc"}
)


def _is_visible(char: str) -> bool:
    """False for whitespace, controls, default-ignorable code points and blanks.

    Format characters count as invisible too, except the prepended concatenation marks. Part of
    BR-09's "a title must not be empty".
    """
    category = unicodedata.category(char)
    if char.isspace() or category == "Cc" or char in _BLANK_GLYPHS:
        return False
    if category == "Cf" and char not in _PREPENDED_CONCATENATION_MARKS:
        return False
    code = ord(char)
    return not any(low <= code <= high for low, high in _DEFAULT_IGNORABLE)


def _has_visible_character(title: str) -> str:
    """Refuse a title that shows nothing, e.g. only zero-width spaces. Implements BR-09."""
    if not any(_is_visible(char) for char in title):
        raise PydanticCustomError(
            "title_not_visible", "The title needs at least one visible character"
        )
    return title


Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH),
    AfterValidator(_no_nul),
    AfterValidator(_has_visible_character),
]


class RouteSummary(BaseModel):
    """One row of "My routes", with the version a rename or deletion from the list sends."""

    id: uuid.UUID
    title: str | None
    start_date: date
    day_count: int
    updated_at: datetime
    version: int
    cover_places: list[str] = Field(default_factory=list)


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
    transport_mode: TransportMode | None = None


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


class StoredPreferences(BaseModel):
    """Traveler-chosen active schedule/transport preferences shown on the route page (CR-16)."""

    max_walking_minutes: int | None = None
    category_weights: dict[CategoryCode, int] = Field(default_factory=dict)
    transit_modes: list[TransitMode] = Field(default_factory=list)
    day_start_minute: int | None = None
    day_end_minute: int | None = None
    day_hours_overrides: dict[int, DayHoursOverride] = Field(default_factory=dict)
    lunch_minute: int | None = None
    dinner_minute: int | None = None
    meal_minutes: int | None = None
    meal_times_overrides: dict[int, MealTimesOverride] = Field(default_factory=dict)


class StoredRoute(BaseModel):
    """A route as stored, plus a warning for each visit of a place that is no longer active."""

    id: uuid.UUID
    status: RouteStatus
    title: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    trip: StoredTrip
    preferences: StoredPreferences = Field(
        default_factory=StoredPreferences,
        json_schema_extra=optional_in_typescript,
    )
    route: Route
    places: dict[int, StoredPlace] = Field(
        description="The visited places, and the places a warning names (FR-41), by `place_id`"
    )
    transport_try: Money = Field(
        description="The route's transport estimate, also itemized in admission pricing (FR-54)"
    )
    day_totals: list[DayTotal] = Field(
        description="Per day, in day order: transport estimate and cost; the costs add up to "
        "`total_cost_try` (FR-54, NFR-28)"
    )
    visited_place_ids: list[int] = Field(
        default_factory=list,
        description="The route's visits the traveler marked as visited, by `place_id` (FR-81)",
        json_schema_extra=optional_in_typescript,
    )
    explanation_languages: list[Language] = Field(
        default_factory=list,
        description="The languages the route's explanations are written in; the page asks for a "
        "translation when another one than its own is among them (FR-24, CR-26)",
        json_schema_extra=optional_in_typescript,
    )


class VisitedPlaces(BaseModel):
    """The visits of a route that are marked as visited (FR-81)."""

    place_ids: list[int]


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


class ExplanationRequest(BaseModel):
    """The language the page shows (CR-26, NFR-31)."""

    model_config = ConfigDict(extra="forbid")

    language: Language


class TranslatedExplanation(BaseModel):
    """An explanation of the route and its text in the language asked for."""

    original: str
    text: str


class ExplanationTranslations(BaseModel):
    """The translated explanations of a route (FR-24, CR-26). A text that is not in the list is
    shown as it was written.

    `status`: `complete` when nothing is missing; `unavailable` when the LLM gave no usable answer
    for some of them; `daily_limit` when the traveler has used today's translations (FR-29).
    """

    language: Language
    status: Literal["complete", "unavailable", "daily_limit"]
    translations: list[TranslatedExplanation]
