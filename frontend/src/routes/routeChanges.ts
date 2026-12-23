import type { StoredRoute } from '@/api/savedRoutes'
import { texts } from '@/i18n'
import { stopCost } from './cardPricing'
import { clock } from './visitFormat'

/** What changed for a visit; written when it is shown, in the language chosen then. */
export type ChangeLabel = () => string

/** FR-48, FR-50–54. Compare confirmed versions, numbering visits as the map does, without meals. */
export function routeChanges(before: StoredRoute, after: StoredRoute) {
  const visits = (route: StoredRoute) =>
    route.route.days.flatMap((day) =>
      day.stops
        .filter((s) => s.kind === 'visit' && s.place_id != null)
        .map((stop, i) => ({ stop, day: day.day_number, number: i + 1 })),
    )
  const previous = new Map(visits(before).map((visit) => [visit.stop.place_id, visit]))
  const changes = new Map<number, ChangeLabel>()
  let firstDay: number | undefined
  for (const { stop, day, number } of visits(after)) {
    const id = stop.place_id
    if (id == null) continue
    const old = previous.get(id)
    let label: ChangeLabel
    if (!old) label = () => texts().changes.added
    else if (old.day !== day) label = () => texts().changes.day(old.day, day)
    else if (old.number !== number) label = () => texts().changes.stop(old.number, number)
    else if (old.stop.arrival_minute !== stop.arrival_minute)
      label = () => clock(old.stop.arrival_minute) + ' → ' + clock(stop.arrival_minute)
    else if (old.stop.departure_minute !== stop.departure_minute)
      label = () => clock(old.stop.departure_minute) + ' → ' + clock(stop.departure_minute)
    else if (stopCost(before, old.stop) !== stopCost(after, stop))
      label = () => stopCost(before, old.stop) + ' → ' + stopCost(after, stop)
    else if (
      old.stop.travel_mode !== stop.travel_mode ||
      old.stop.travel_minutes_from_previous !== stop.travel_minutes_from_previous
    )
      label = () => texts().changes.travel
    else if (old.stop.position !== stop.position) label = () => texts().changes.order
    else continue
    changes.set(id, label)
    firstDay ??= day
  }
  let firstLeg: number | undefined
  if (firstDay === undefined) {
    const stayKey = (route: StoredRoute, dayNumber: number) =>
      JSON.stringify(
        (route.route.days.find((d) => d.day_number === dayNumber)?.stops ?? [])
          .filter((s) => s.kind === 'accommodation')
          .map((s) => [s.label, s.arrival_minute, s.departure_minute]),
      )
    for (const day of after.route.days) {
      if (stayKey(before, day.day_number) !== stayKey(after, day.day_number)) {
        firstDay = day.day_number
        const addedStay = day.stops.find((s) => s.kind === 'accommodation')
        if (addedStay) firstLeg = -addedStay.position
        break
      }
    }
  }
  return { changes, firstDay, firstLeg }
}
