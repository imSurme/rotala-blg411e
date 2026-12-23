"""What the code computes from our data for the route prompt (WBS-4.3, issue #189, Q-94).

Shared by route generation (WBS-4.4) and a text edit's regeneration (WBS-6.2), so both send the
same prompt. It lives in `generation/`, not `llm/`, because it reads the route engine's costs,
load and rules: `llm` and `route_engine` do not import each other (Q-23).

- **Entry budget:** the trip's budget minus the meal and transport estimates of all its days
  (`DayPlanCosts`, BR-11), in whole lira rounded down, never below 0 (BR-05 allows a budget below
  the estimates; the route then gets `BUDGET_BELOW_ESTIMATES`).
- **Visit minutes of a day:** the pace's daily load (visits and travel, FR-36) minus
  `TRAVEL_SHARE` for travel, rounded down to 5 minutes. Travel is not known before the route is
  ordered, so a share of the load is set aside for it.
- **Candidates:** WBS-4.2's prompt fields (`to_prompt_candidate_dict`, Deniz) plus the fee for
  the traveler's visitor type in whole lira rounded up, and the area of the location
  (`areas.area_of`). Both callers send the fees the route engine checks (`engine_fees`, BR-01),
  so the prompt and the repair read one source; in a regeneration a kept visit carries its
  planned fee (FR-43, Celil and Deniz on #194). With museum cards on, a place that the traveler's
  card opens costs at most the card's price (#176).
- **Privacy boundary (NFR-15, PO 16 Dec, Q-94):** the location, the distance to the
  accommodation, the popularity and the score stay out. The candidates are sent in candidate
  selection's ranking order, and that ranking includes the distance to the accommodation (0.15 of
  the score; a hotel changes the rank of 3 to 4 of 60 candidates). So the raw fields are never
  sent, but the order, the fees and the entry budget let a provider infer a little: roughly the
  part of the city the traveler stays in, the visitor type (from the fees) and the budget level's
  money left for entries. The PO accepted this on 16 Dec.
"""

import math
from collections.abc import Mapping
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.candidates.selection import to_prompt_candidate_dict
from app.llm.areas import area_of
from app.llm.prompts import PromptCandidate, TripPreferences
from app.route_engine.costs import DayPlanCosts, card_price_caps, lookup_fee
from app.route_engine.validate import PlaceData, TripRules
from app.schemas.candidate import CandidatePlace
from app.schemas.llm_route import PlaceId
from app.schemas.trip import BudgetLevel, CategoryCode, Language, Pace

# Share of the daily load set aside for travel between the visits (issue #189).
TRAVEL_SHARE = 0.2


def entry_budget_try(budget_try: Decimal, plan: DayPlanCosts, day_count: int) -> int:
    """What the budget leaves for entry fees, in whole lira. Implements FR-24 (Q-94, BR-11)."""
    left = budget_try - plan.per_day * day_count
    return max(0, int(left.to_integral_value(rounding=ROUND_FLOOR)))


def day_visit_minutes(load_limit: int) -> int:
    """The visit minutes of a day: the daily load without the travel share, down to 5 minutes.
    Implements FR-24 (#189, BR-11)."""
    minutes = math.floor(load_limit * (1 - TRAVEL_SHARE) / 5) * 5
    return max(5, minutes)


def engine_fees(data: PlaceData, rules: TripRules) -> dict[int, Decimal | None]:
    """The fee in lira that the prompt gives for each place of `data` (None = unknown).

    It is the fee the route engine checks (`lookup_fee`, BR-01); with `with_planned_fees`, a kept
    visit's is its planned fee (FR-43). When museum cards are priced, a place whose ticket the
    traveler's card can replace costs at most the card's price (`card_price_caps`). Implements
    FR-24, FR-70 (#176).
    """
    fees = {
        place_id: lookup_fee(place, rules.visitor_type, rules.eur_try_rate).amount_try
        for place_id, place in data.fees.items()
    }
    caps = card_price_caps(
        data.fees,
        visitor_type=rules.visitor_type,
        catalog=rules.admission_catalog,
        previous_purchase=rules.previous_purchase,
        eur_try_rate=rules.eur_try_rate,
    )
    return {
        place_id: fee if fee is None or place_id not in caps else min(fee, caps[place_id])
        for place_id, fee in fees.items()
    }


def prompt_candidate(
    candidate: CandidatePlace, fees: Mapping[int, Decimal | None] | None = None
) -> PromptCandidate:
    """The prompt's view of a candidate: its fields, its fee and its area. Implements FR-24 and
    NFR-15 (#189).

    The fee is `fees[candidate.id]` when given (the fees the engine checks, `engine_fees`; None
    there means unknown), else the candidate's `estimated_fee_try`, which candidate selection
    chooses by the same rule (BR-01, FR-43, FR-47).
    """
    fee = (
        fees[candidate.id]
        if fees is not None and candidate.id in fees
        else (candidate.estimated_fee_try)
    )
    return PromptCandidate(
        **to_prompt_candidate_dict(candidate),
        area=area_of(candidate.lat, candidate.lon),
        fee_try=None if fee is None else int(fee.to_integral_value(rounding=ROUND_CEILING)),
    )


def trip_preferences(
    *,
    day_count: int,
    interests: list[CategoryCode],
    pace: Pace,
    budget_level: BudgetLevel,
    rules: TripRules,
    required_ids: frozenset[PlaceId] = frozenset(),
    language: Language = "en",
) -> TripPreferences:
    """The prompt's trip, with the entry budget and the visit minutes of a day from `rules`
    (the same budget, estimates and load the route engine checks) and the language of the
    explanations (CR-05). Implements FR-24, NFR-15."""
    return TripPreferences(
        start_date=rules.start_date,
        day_count=day_count,
        interests=interests,
        pace=pace,
        budget_level=budget_level,
        entry_budget_try=entry_budget_try(rules.budget_try, rules.plan, day_count),
        day_visit_minutes=day_visit_minutes(rules.load_limit),
        required_ids=required_ids,
        language=language,
    )
