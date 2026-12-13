"""Request bodies of the manual edits (WBS-7.1, issue #73).

Removing a visit has no body (`?version=` in the query). Each edit names the version it is based
on (FR-63) and a visit by its `place_id`, because a place appears at most once in a route
(BR-04). Unknown fields are rejected (NFR-12). Whether `day` is one of the route's days is checked
against the route (`day_out_of_range`), so day 0 gets the same error as a day after the trip.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

BIGINT_MAX = 2**63 - 1  # places.id is a bigint

Version = Annotated[StrictInt, Field(ge=1, description="The version the change is based on")]
# A larger id cannot exist; without the bound the database would refuse the query (a 500).
PlaceId = Annotated[StrictInt, Field(ge=1, le=BIGINT_MAX)]


class VisitMove(BaseModel):
    """Move a visit one place up or down within its day. Implements FR-51."""

    model_config = ConfigDict(extra="forbid")

    version: Version
    direction: Literal["up", "down"]


class VisitAdd(BaseModel):
    """Add a found place to a day of the route. Implements FR-52."""

    model_config = ConfigDict(extra="forbid")

    version: Version
    place_id: PlaceId
    day: StrictInt = Field(description="A day of the route, 1 to its number of days")
