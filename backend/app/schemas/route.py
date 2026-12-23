"""Validated route returned by the route engine (WBS-4.1, issue #10).

The route engine turns an `LLMRoute` into this: visits and meal breaks with planned times, travel
legs, costs in lira, totals and warnings. Field names follow `route_stops` and `routes.warnings`
in docs/design/DatabaseSchema.md. The API response wraps a route with the database fields `id`,
`status`, `title` and `version`, so they are not part of this model.

Only rules that hold for every route are checked here. Opening hours, the budget and the daily
load are checked by the validation layer (WBS-5.2), which reports them as warnings.
"""

from decimal import Decimal
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.schemas.admission_pricing import AdmissionPricingV1
from app.schemas.admission_pricing import Money as Money
from app.schemas.llm_route import MAX_DAYS, PlaceId

MAX_STOPS_PER_DAY = 17  # 13 visits (BR-04) + 2 meal breaks + up to 2 accommodation stops (CR-16)
# Minutes after midnight of the trip day; above 1440 is the next night (Q-09a in the schema).
MAX_MINUTE = 2880
MAX_LABEL_LENGTH = 200
MAX_EXPLANATION_LENGTH = 1000  # route_stops.explanation

Minute = Annotated[StrictInt, Field(ge=0, le=MAX_MINUTE)]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_LABEL_LENGTH)
]
Explanation = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_EXPLANATION_LENGTH)
]
# A code the UI turns into text, e.g. HOURS_UNKNOWN; never a ready-made sentence.
WarningCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$")]


class MealSuggestion(BaseModel):
    """A local dish for a meal break (CR-06, issue #178): never a restaurant, never a price. The
    names are the Turkish one and the English one, like a place's `name` and `name_en`."""

    code: str
    name: str
    name_en: str


class RouteStop(BaseModel):
    position: Annotated[StrictInt, Field(ge=1)]
    kind: Literal["visit", "meal", "accommodation"]
    place_id: PlaceId | None = None
    label: Label | None = None
    arrival_minute: Minute
    departure_minute: Minute
    travel_minutes_from_previous: Annotated[StrictInt, Field(ge=0)] | None = None
    travel_mode: Literal["walking", "driving"] | None = None
    cost_try: Money | None = None  # None = unknown, 0 = free
    explanation: Explanation | None = None
    suggestion: MealSuggestion | None = Field(
        default=None,
        description="On a lunch or dinner break of a stored route: a local dish that fits the "
        "area and the budget level, never a restaurant or a price; computed when the route is "
        "read, never stored (FR-37, CR-06)",
    )

    @model_validator(mode="after")
    def _check_stop(self) -> Self:
        if self.kind == "visit" and self.place_id is None:
            raise ValueError("a visit needs a place_id")
        if self.kind != "visit" and self.place_id is not None:
            raise ValueError(f"a {self.kind} has no place_id")
        if self.kind != "meal" and self.suggestion is not None:
            raise ValueError("only a meal has a suggestion")
        if self.arrival_minute > self.departure_minute:
            raise ValueError(
                f"arrival_minute {self.arrival_minute} is after "
                f"departure_minute {self.departure_minute}"
            )
        if (self.travel_minutes_from_previous is None) != (self.travel_mode is None):
            raise ValueError("travel_minutes_from_previous and travel_mode must be set together")
        return self


class RouteDay(BaseModel):
    day_number: StrictInt
    stops: list[RouteStop] = Field(min_length=1, max_length=MAX_STOPS_PER_DAY)

    @model_validator(mode="after")
    def _check_positions_and_times(self) -> Self:
        positions = [stop.position for stop in self.stops]
        if positions != list(range(1, len(self.stops) + 1)):
            raise ValueError(f"position must be 1, 2, 3, ... in order; got {positions}")

        # Waiting is allowed (e.g. until a museum opens), going back in time is not.
        for previous, stop in pairwise(self.stops):
            earliest = previous.departure_minute + (stop.travel_minutes_from_previous or 0)
            if stop.arrival_minute < earliest:
                raise ValueError(
                    f"stop {stop.position} arrives at {stop.arrival_minute}, before {earliest}"
                )
        return self


class RouteWarning(BaseModel):
    """A validation finding, e.g. {"code": "HOURS_UNKNOWN", "day": 1, "position": 3}.

    `place_id` names a place that is not a stop, e.g. a required place left out of the timeline
    (FR-41; Q-37, PO 5 Dec): only a warning without a position has one, since a stop already
    names its place.
    """

    model_config = ConfigDict(extra="forbid")

    code: WarningCode
    day: Annotated[StrictInt, Field(ge=1)] | None = None  # None = the whole route
    position: Annotated[StrictInt, Field(ge=1)] | None = None  # None = the whole day
    # A place that is not a stop; left out of the output when null, so the other warnings keep
    # their shape (stored rows, API answers).
    place_id: Annotated[StrictInt, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def _check_place(self) -> Self:
        if self.position is not None and self.day is None:
            raise ValueError("a warning with a position also needs a day")
        if self.position is not None and self.place_id is not None:
            raise ValueError("a warning on a stop names no place_id; the stop names the place")
        return self


class Route(BaseModel):
    days: list[RouteDay] = Field(min_length=1, max_length=MAX_DAYS)
    total_cost_try: Money
    total_travel_minutes: Annotated[StrictInt, Field(ge=0)]
    warnings: list[RouteWarning] = Field(default_factory=list)
    admission_pricing: AdmissionPricingV1 | None = Field(
        default=None, exclude_if=lambda snapshot: snapshot is None
    )

    def check_admission_pricing(self, visitor_type: str) -> None:
        """Verify the snapshot against the itinerary before reading or storing it (FR-43, FR-54)."""
        pricing = self.admission_pricing
        if pricing is None:
            return
        expected = [
            (day.day_number, stop.position, stop.place_id, stop.cost_try)
            for day in self.days
            for stop in day.stops
            if stop.kind == "visit"
        ]
        actual = [
            (visit.day_number, visit.position, visit.place_id, visit.original_fee.amount_try)
            for visit in pricing.visits
        ]
        if pricing.visitor_type != visitor_type or actual != expected:
            raise ValueError("admission pricing visits or visitor type do not match the route")
        if [day.day_number for day in pricing.days] != [day.day_number for day in self.days]:
            raise ValueError("admission pricing days do not match the route")

        visit_ids = {visit.place_id for visit in pricing.visits}
        if any(
            visit.shared_ticket_parent_place_id not in visit_ids - {visit.place_id}
            for visit in pricing.visits
            if visit.shared_ticket_parent_place_id is not None
        ):
            raise ValueError("admission pricing includes a missing shared-ticket parent")
        purchase = pricing.purchase
        covered = {v.place_id for v in pricing.visits if v.admission in {"card", "partial_card"}}
        if (
            bool(purchase) != (pricing.selected_option == "card")
            or (purchase is None and covered)
            or (
                purchase
                and (
                    purchase.quote.visitor_type != visitor_type
                    or not covered
                    or set(purchase.covered_place_ids) != covered
                    or len(purchase.covered_place_ids) != len(covered)
                    or purchase.charge_day
                    != next(
                        v.day_number
                        for v in pricing.visits
                        if v.place_id == purchase.covered_place_ids[0]
                    )
                )
            )
        ):
            raise ValueError("admission pricing purchase does not match the covered visits")
        if pricing.comparison and not set(pricing.comparison.window.covered_place_ids) <= visit_ids:
            raise ValueError("admission pricing comparison refers to an absent visit")

        for itinerary_day, priced_day in zip(self.days, pricing.days, strict=True):
            charges = [stop.cost_try for stop in itinerary_day.stops if stop.kind == "meal"]
            meal_cost = sum((amount for amount in charges if amount is not None), Decimal(0))
            for visit in pricing.visits:
                if visit.day_number == priced_day.day_number:
                    charges.append(visit.effective_admission_try)
                    charges.extend(extra.quote.amount_try for extra in visit.additional_charges)
            card_cost = (
                purchase.quote.price_try
                if purchase and purchase.charge_day == priced_day.day_number
                else Decimal(0)
            )
            known_cost = sum(
                (amount for amount in charges if amount is not None),
                priced_day.transport_try + card_cost,
            )
            if (
                priced_day.meal_try != meal_cost
                or priced_day.card_charge_try != card_cost
                or priced_day.total.known_try != known_cost
                or priced_day.total.complete != (None not in charges)
            ):
                raise ValueError("admission pricing day total does not match its charges")
        if (
            pricing.total.known_try != self.total_cost_try
            or pricing.total.known_try != sum(day.total.known_try for day in pricing.days)
            or pricing.total.complete != all(day.total.complete for day in pricing.days)
        ):
            raise ValueError("admission pricing route total does not match its days")

    @model_validator(mode="after")
    def _check_route(self) -> Self:
        day_numbers = [day.day_number for day in self.days]
        if day_numbers != list(range(1, len(self.days) + 1)):
            raise ValueError(f"day_number must be 1, 2, 3, ... in order; got {day_numbers}")

        seen: set[int] = set()
        for day in self.days:
            for stop in day.stops:
                if stop.place_id is None:
                    continue
                if stop.place_id in seen:
                    raise ValueError(f"place_id {stop.place_id} appears more than once")
                seen.add(stop.place_id)

        for index, warning in enumerate(self.warnings):
            if warning.day is None:
                continue
            target = f"day {warning.day}"
            exists = warning.day <= len(self.days)
            if warning.position is not None:
                target += f", position {warning.position}"
                exists = exists and warning.position <= len(self.days[warning.day - 1].stops)
            if not exists:
                raise ValueError(f"warning {index} points to {target}, which is not in the route")
        return self
