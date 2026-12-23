"""Warning codes of the validation layer (FR-42), in one place.

The validator owns this list (DatabaseSchema.md §3.3: warnings are codes, the UI turns them into
text, FR-58). A new code is added here first, so the frontend table can follow it.

Each code, where it applies (a stop, a day or the route) and what it means:

- `PLACE_CLOSED` (stop): The visit is outside the place's opening hours on that date (FR-34)
- `HOURS_UNKNOWN` (stop): No opening hours are known for that date; not treated as closed (FR-34)
- `HOURS_UNVERIFIED` (stop): The hours are the category default; check before going (R-07, FR-42)
- `PRAYER_TIMES` (stop): A place of worship; visits may be restricted at prayer times (FR-42)
- `FEE_UNKNOWN` (stop): No fee is known for this visit; it is not counted as free (BR-01, FR-35)
- `FEE_SYNTHETIC` (stop): The fee is an estimate, not a published price (R3, FR-42)
- `FEE_ASSUMED_FREE` (stop): The fee is the category default or a gateless open-air monument
  default (0 TL), so the visit is assumed free; check before going (Q-53, BR-03, CR-14)
- `BUDGET_INCOMPLETE` (route): A fee is unknown and the known costs are within the budget, so the
  total is only a lower bound (FR-35)
- `BUDGET_EXCEEDED` (route): The known costs alone are above the budget; given instead of
  `BUDGET_INCOMPLETE` (FR-35)
- `BUDGET_BELOW_ESTIMATES` (route): The budget is below the meal and transport estimates (FR-40)
- `TRAVEL_ESTIMATED` (stop): The leg to this stop is a straight-line estimate (FR-32, Q-09b)
- `MEAL_OUTSIDE_WINDOW` (stop): The meal break cannot start inside its window (FR-37)
- `DAY_OVERLOADED` (day): The visits and travel of the day take longer than the daily load
  limit of the pace (FR-36)
- `DAY_WINDOW_EXCEEDED` (stop): The first stop of the day that ends after the configured end of
  the day window, 22:00 by default (FR-36, BR-11)
- `DAY_DOES_NOT_FIT` (day): The day's visits, legs and meals end after the last minute a route can
  hold (48:00), so no timeline is built and the day must be repaired (FR-36, FR-39)
- `PLACE_INACTIVE` (stop): The place was deactivated after the route was stored; added when a
  stored route is opened, never stored (FR-60, FR-65; Q-66)
- `EXPLANATIONS_UNAVAILABLE` (route): No usable LLM answer came, so the route is Rotala's own
  ordering of the candidates and its visits have no explanations; stored with the route (FR-26,
  FR-42; Q-75, added by the generation in WBS-4.4 B2, #108)
- `REQUIRED_PLACE_INACTIVE` (route, with `place_id`): A required place is no longer active, so it
  is not in the timeline; it stays required (FR-41, FR-65; Q-37, Q-90)
- `REQUIRED_PLACE_CLOSED` (route, with `place_id`): A required place is closed on every day of the
  trip by its real hours, so it is not in the timeline; it stays required (FR-41; Q-37, Q-90)
- `REQUIRED_PLACE_NOT_SCHEDULED` (route, with `place_id`): A required place could not be
  scheduled for another reason, e.g. no day has room for it (BR-04); it stays required (FR-41)
"""

PLACE_CLOSED = "PLACE_CLOSED"
HOURS_UNKNOWN = "HOURS_UNKNOWN"
HOURS_UNVERIFIED = "HOURS_UNVERIFIED"
PRAYER_TIMES = "PRAYER_TIMES"
FEE_UNKNOWN = "FEE_UNKNOWN"
FEE_SYNTHETIC = "FEE_SYNTHETIC"
FEE_ASSUMED_FREE = "FEE_ASSUMED_FREE"
BUDGET_INCOMPLETE = "BUDGET_INCOMPLETE"
BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
BUDGET_BELOW_ESTIMATES = "BUDGET_BELOW_ESTIMATES"
TRAVEL_ESTIMATED = "TRAVEL_ESTIMATED"
MEAL_OUTSIDE_WINDOW = "MEAL_OUTSIDE_WINDOW"
DAY_OVERLOADED = "DAY_OVERLOADED"
DAY_WINDOW_EXCEEDED = "DAY_WINDOW_EXCEEDED"
DAY_DOES_NOT_FIT = "DAY_DOES_NOT_FIT"
PLACE_INACTIVE = "PLACE_INACTIVE"
EXPLANATIONS_UNAVAILABLE = "EXPLANATIONS_UNAVAILABLE"
REQUIRED_PLACE_INACTIVE = "REQUIRED_PLACE_INACTIVE"
REQUIRED_PLACE_CLOSED = "REQUIRED_PLACE_CLOSED"
REQUIRED_PLACE_NOT_SCHEDULED = "REQUIRED_PLACE_NOT_SCHEDULED"
