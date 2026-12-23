import type { RouteSummary } from '@/api/savedRoutes'

const DAY = 86_400_000

export interface NextTrip {
  route: RouteSummary
  /** Calendar days until it starts: 0 today, below 0 once it is going on. */
  daysLeft: number
}

/**
 * The saved trip that is going on, or else the one that starts soonest; null when every trip is
 * over. `today` is the date in Istanbul (`todayInIstanbul`), so the count does not depend on the
 * device's time zone. Implements CR-19 (#267) and NFR-31.
 */
export function nextTrip(saved: readonly RouteSummary[], today: string): NextTrip | null {
  let next: NextTrip | null = null
  for (const route of saved) {
    const daysLeft = Math.round((Date.parse(route.start_date) - Date.parse(today)) / DAY)
    if (daysLeft + route.day_count <= 0) continue
    if (!next || daysLeft < next.daysLeft) next = { route, daysLeft }
  }
  return next
}
