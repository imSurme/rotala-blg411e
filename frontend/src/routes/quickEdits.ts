import type { StoredRoute } from '@/api/savedRoutes'
import { texts } from '@/i18n'

/** One of the editor's quick edits, written for the route on the screen. */
export interface QuickEdit {
  id: 'walking' | 'category' | 'budget'
  text: string
}

type Category = StoredRoute['places'][string]['category_code']

/**
 * Three quick edits that would change this route: a shorter longest walk, fewer of the interest
 * with the most visits (or more of another category for a single interest, Q-85), and a budget
 * the route does not have yet: lower when the route fits, higher when it goes over (FR-46).
 */
export function quickEdits(route: StoredRoute): QuickEdit[] {
  const t = texts()
  const visits = route.route.days.flatMap((d) => d.stops.filter((s) => s.kind === 'visit'))
  const longest = Math.max(
    0,
    ...visits
      .filter((s) => s.travel_mode === 'walking')
      .map((s) => s.travel_minutes_from_previous ?? 0),
  )
  const { interests } = route.trip
  const name = (code: Category) => ({ plural: t.categories[code], one: t.route.categories[code] })
  let category: string
  if (interests.length > 1) {
    const count = (code: Category) =>
      visits.filter((s) => route.places[String(s.place_id)]?.category_code === code).length
    const most = [...interests].sort((a, b) => count(b) - count(a))[0]
    category = t.editor.quickEdits.fewer(name(most))
  } else category = t.editor.quickEdits.more(name(interests[0] === 'park' ? 'viewpoint' : 'park'))
  const budget = Number(route.trip.budget_try)
  const total = Number(route.route.total_cost_try)
  const amount =
    total > budget
      ? Math.ceil(total / 500) * 500
      : Math.max(500, Math.floor((budget * 0.8) / 500) * 500)
  return [
    { id: 'walking', text: t.editor.quickEdits.walking(longest > 10 ? 10 : 5) },
    { id: 'category', text: category },
    { id: 'budget', text: t.editor.quickEdits.budget(String(amount)) },
  ]
}
