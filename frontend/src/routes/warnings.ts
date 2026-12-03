import type { RouteWarning } from '@/api/savedRoutes'

/**
 * The text of each warning code of the validation layer (backend/app/route_engine/warning_codes.py,
 * FR-42), so the traveler never sees a code (FR-58). The texts of the scenarios are used as they
 * are (route_view.feature, validation.feature, route_generation.feature).
 */
const TEXTS: Record<string, string> = {
  HOURS_UNKNOWN: 'Opening hours for this date are unknown',
  HOURS_UNVERIFIED: 'Check the opening hours before you go',
  PRAYER_TIMES: 'Visits may be restricted during prayer times',
  FEE_UNKNOWN: 'The entry fee is unknown and is not counted as free',
  FEE_SYNTHETIC: 'The entry fee is an estimate, not a published price',
  FEE_ASSUMED_FREE: 'Assumed free; check the entry fee before you go',
  BUDGET_INCOMPLETE: 'Some entry fees are unknown, so the total is only a lower bound',
  BUDGET_EXCEEDED: 'The planned costs are above your budget',
  BUDGET_BELOW_ESTIMATES: 'Your budget does not cover the meal and transport estimates',
  TRAVEL_ESTIMATED: 'The travel time is a straight-line estimate',
  MEAL_OUTSIDE_WINDOW: 'This meal could not be placed in its usual time window',
  DAY_OVERLOADED: 'This day is longer than your pace allows',
  DAY_WINDOW_EXCEEDED: 'From here the day runs past its usual end',
  DAY_DOES_NOT_FIT: 'This day is too full to be planned; edit it to make room',
  PLACE_INACTIVE: 'This place is currently not available',
  // Planned with WBS-4.4 (Q-75, #108): a route ordered without the LLM.
  EXPLANATIONS_UNAVAILABLE: 'Explanations are not available for this route',
}

const closedDate = new Intl.DateTimeFormat('en-GB', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
})

/**
 * A warning as plain text. A closed visit names its place and date ("Topkapı Palace is closed on
 * Tuesday, 29 December"); a code this table does not know yet still gets a plain text. Implements
 * FR-58.
 */
export function warningText(
  warning: Pick<RouteWarning, 'code'>,
  context: { placeName?: string; date?: Date } = {},
): string {
  if (warning.code === 'PLACE_CLOSED') {
    const { placeName, date } = context
    return placeName && date
      ? `${placeName} is closed on ${closedDate.format(date).replace(/^(\w+) /, '$1, ')}`
      : 'This place is closed at the planned time'
  }
  return TEXTS[warning.code] ?? 'Check this before you go'
}
