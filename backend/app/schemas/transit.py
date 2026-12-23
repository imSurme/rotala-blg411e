"""Public transport suggestions next to the legs of a stored route (FR-69, R17 #177).

Information only: the route's order, times, travel legs and costs stay as the route engine
planned them (ORS); these come from Google Routes and are never stored.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

LegStatus = Literal["suggested", "walking_shorter", "no_transit", "limit_reached", "unavailable"]
Point = tuple[float, float]  # [lat, lon], 5 decimals


class TransitLine(BaseModel):
    """One ride of a suggestion, e.g. T1 from Gülhane to Karaköy."""

    name: str | None = Field(description='The short name ("T1", "66") or else the full name')
    vehicle: str | None = Field(description='Google\'s vehicle type, e.g. "TRAM", "BUS", "FERRY"')
    color: str | None = Field(description="The line's color as #rrggbb, if Google has one")
    from_stop: str | None = Field(description="Where to board, as on the signs")
    to_stop: str | None = Field(description="Where to get off")
    stop_count: Annotated[int, Field(ge=0)] | None = Field(description="Stops ridden")
    minutes: Annotated[int, Field(ge=0)]
    path: list[Point] = Field(description="The ride's path on the map as [lat, lon] points")


class TransitSuggestion(BaseModel):
    minutes: Annotated[int, Field(ge=0)] = Field(
        description="The whole trip, walking to and from the stops included"
    )
    walking_minutes: Annotated[int, Field(ge=0)]
    distance_meters: Annotated[int, Field(ge=0)] | None
    lines: list[TransitLine] = Field(description="The rides in order; empty means only walking")
    walks: list[list[Point]] = Field(
        default_factory=list,
        description="The walks in order (to the first stop, between rides, from the last stop) "
        "as [lat, lon] points, so the map joins the places to the rides",
    )


class TransitLeg(BaseModel):
    """The leg from one visit to the next visit of the same day; meals are skipped."""

    day_number: int
    from_place_id: int | None = Field(
        description="The visit the leg leaves; null for a day's first leg from the accommodation"
    )
    to_place_id: int | None = Field(
        description="The visit the leg arrives at; null for a return leg to the accommodation"
    )
    to_position: int = Field(description="The `position` of the visit the leg arrives at")
    status: LegStatus = Field(
        description="`suggested`: see `suggestion`. Every other status is a short notice under "
        "the leg: `walking_shorter`: Google's answer has no ride, or on a walking leg is not "
        "shorter than the planned walk; `no_transit`: Google found "
        "no transit connection; `limit_reached`: Google's quota or rate limit is reached; "
        "`unavailable`: Google did not answer in time, failed, or no key is set"
    )
    suggestion: TransitSuggestion | None
    estimated: bool = Field(
        description="True when Google could not be asked for the trip's date (it has passed, is "
        "within minutes, or is more than 100 days ahead): the suggestion is for the same weekday "
        "and time in the coming week, and the page says so"
    )


class RouteTransit(BaseModel):
    version: int = Field(
        description="The route's version the suggestions are for; the page drops an answer for "
        "another version than the one it shows"
    )
    available: bool = Field(
        description="False when no key is set, or requests were needed and none got an answer; "
        'the page then says "Transit information is not available", unless a leg is '
        "`limit_reached`, whose notice it shows instead"
    )
    legs: list[TransitLeg]
