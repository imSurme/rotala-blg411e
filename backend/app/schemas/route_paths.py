"""The way of a day's walks and drives along the streets, for the map (CR-20, FR-56).

Information only: the route's times, costs and order stay as planned, and nothing is stored.
"""

from pydantic import BaseModel, Field

from app.schemas.transit import Point


class LegPath(BaseModel):
    to_position: int = Field(description="The `position` of the stop the leg arrives at")
    path: list[Point] = Field(
        description="The way as [lat, lon] points, from the last place to the next one"
    )


class DayPaths(BaseModel):
    version: int = Field(
        description="The route's version the paths are for; the page drops an answer for another "
        "version than the one it shows"
    )
    day_number: int
    legs: list[LegPath] = Field(
        description="Only the legs with a known way; the map keeps a straight line for the others"
    )
