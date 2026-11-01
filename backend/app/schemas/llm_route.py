"""Route format returned by the LLM (WBS-4.1, issue #10).

The LLM only picks places from the candidate list, orders them into days and explains each
stop. Times, fees, travel legs and meal breaks are added later by the route engine. Field names
follow `route_stops` in docs/design/DatabaseSchema.md; a stop's position is its list index + 1.

Checking that every place ID is in the candidate list is not done here (WBS-4.4).
"""

from typing import Annotated, Self

from pydantic import BaseModel, Field, StrictInt, StringConstraints, model_validator

MAX_DAYS = 7  # Q-07b in the database schema
# Same limit as route.py, which imports from this module; a test keeps the two equal.
MAX_STOPS_PER_DAY = 15
MAX_EXPLANATION_LENGTH = 200  # route_stops.explanation allows 1000; LLM text stays short

# Strict: "12", 12.5 and true are rejected instead of being turned into place IDs.
PlaceId = Annotated[StrictInt, Field(gt=0)]
Explanation = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_EXPLANATION_LENGTH)
]


class LLMStop(BaseModel):
    place_id: PlaceId
    explanation: Explanation


class LLMDay(BaseModel):
    day_number: StrictInt
    stops: list[LLMStop] = Field(min_length=1, max_length=MAX_STOPS_PER_DAY)


class LLMRoute(BaseModel):
    days: list[LLMDay] = Field(min_length=1, max_length=MAX_DAYS)

    @model_validator(mode="after")
    def _check_days_and_places(self) -> Self:
        day_numbers = [day.day_number for day in self.days]
        if day_numbers != list(range(1, len(self.days) + 1)):
            raise ValueError(f"day_number must be 1, 2, 3, ... in order; got {day_numbers}")

        seen: set[int] = set()
        for day in self.days:
            for stop in day.stops:
                if stop.place_id in seen:
                    raise ValueError(f"place_id {stop.place_id} appears more than once")
                seen.add(stop.place_id)
        return self
