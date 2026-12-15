"""What the code computes from our data for the route prompt (WBS-4.3, issue #189, Q-94).

Shared by route generation (WBS-4.4) and a text edit's regeneration (WBS-6.2), so both send the
same prompt:

- **Entry budget:** the trip's budget minus the meal and transport estimates of all its days
  (`DayPlanCosts`, BR-11), in whole lira rounded down, never below 0 (BR-05 allows a budget below
  the estimates; the route then gets `BUDGET_BELOW_ESTIMATES`).
- **Visit minutes of a day:** the pace's daily load (visits and travel, FR-36) minus
  `TRAVEL_SHARE` for travel, rounded down to 5 minutes. Travel is not known before the route is
  ordered, so a share of the load is set aside for it.
- **Candidates:** WBS-4.2's prompt fields (`to_prompt_candidate_dict`, Deniz) plus the fee for
  the traveler's visitor type (`estimated_fee_try`, chosen by candidate selection like the route
  engine's `lookup_fee`, BR-01) in whole lira rounded up, and the area of the location
  (`areas.area_of`). The location, the distance to the accommodation, the popularity and the
  score stay out (NFR-15).
"""

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.candidates.selection import to_prompt_candidate_dict
from app.llm.areas import area_of
from app.llm.prompts import PromptCandidate, TripPreferences
from app.route_engine.costs import DayPlanCosts
from app.route_engine.validate import TripRules
from app.schemas.candidate import CandidatePlace
from app.schemas.llm_route import PlaceId
from app.schemas.trip import BudgetLevel, CategoryCode, Pace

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


def prompt_candidate(candidate: CandidatePlace) -> PromptCandidate:
    """The prompt's view of a candidate: its fields, its fee and its area. Implements FR-24 and
    NFR-15 (#189)."""
    fee = candidate.estimated_fee_try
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
) -> TripPreferences:
    """The prompt's trip, with the entry budget and the visit minutes of a day from `rules`
    (the same budget, estimates and load the route engine checks). Implements FR-24, NFR-15."""
    return TripPreferences(
        start_date=rules.start_date,
        day_count=day_count,
        interests=interests,
        pace=pace,
        budget_level=budget_level,
        entry_budget_try=entry_budget_try(rules.budget_try, rules.plan, day_count),
        day_visit_minutes=day_visit_minutes(rules.load_limit),
        required_ids=required_ids,
    )
