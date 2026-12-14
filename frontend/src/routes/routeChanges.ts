import type { StoredRoute } from '@/api/savedRoutes'
import { clock, cost } from './visitFormat'

/** FR-48, FR-50–54. Compare confirmed versions, numbering visits as the map does, without meals. */
export function routeChanges(before: StoredRoute, after: StoredRoute) {
  const visits = (route: StoredRoute) =>
    route.route.days.flatMap((day) =>
      day.stops
        .filter((s) => s.kind === 'visit' && s.place_id != null)
        .map((stop, i) => ({ stop, day: day.day_number, number: i + 1 })),
    )
  const previous = new Map(visits(before).map((visit) => [visit.stop.place_id, visit]))
  const changes = new Map<number, string>()
  let firstDay: number | undefined
  for (const { stop, day, number } of visits(after)) {
    const id = stop.place_id
    if (id == null) continue
    const old = previous.get(id)
    let label: string
    if (!old) label = 'Added'
    else if (old.day !== day) label = `Day ${old.day} → ${day}`
    else if (old.number !== number) label = `Stop ${old.number} → ${number}`
    else if (old.stop.arrival_minute !== stop.arrival_minute)
      label = clock(old.stop.arrival_minute) + ' → ' + clock(stop.arrival_minute)
    else if (old.stop.departure_minute !== stop.departure_minute)
      label = clock(old.stop.departure_minute) + ' → ' + clock(stop.departure_minute)
    else if (old.stop.cost_try !== stop.cost_try)
      label = cost(old.stop.cost_try ?? null) + ' → ' + cost(stop.cost_try ?? null)
    else if (
      old.stop.travel_mode !== stop.travel_mode ||
      old.stop.travel_minutes_from_previous !== stop.travel_minutes_from_previous
    ) label = 'Travel changed'
    else if (old.stop.position !== stop.position) label = 'Order changed'
    else continue
    changes.set(id, label)
    firstDay ??= day
  }
  return { changes, firstDay }
}
