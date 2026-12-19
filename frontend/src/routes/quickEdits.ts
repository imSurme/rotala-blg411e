import type { StoredRoute } from '@/api/savedRoutes'
import { texts } from '@/i18n'

/** One of the editor's quick edits, written for the route on the screen. */
export interface QuickEdit {
  id: 'walking' | 'category' | 'budget'
  text: string
}

type Category = StoredRoute['places'][string]['category_code']

/**
 * Up to three quick edits, each of which would change this route on the screen: a shorter longest
 * walk, fewer of the interest with the most visits (or more of another category for a single
 * interest, Q-85), and a budget the route does not have yet: lower when the route fits, higher
 * when it goes over (FR-46). An edit that would change nothing is left out (PO decision 19 Dec,
 * #219 review): no walk longer than 5 minutes, a budget equal to the current one or on the wrong
 * side of it (a route that fits never gets a higher one), or no visit of
 * the interest to make fewer. "More" is offered only for a category outside the interests (a
 * category the traveler asked more of becomes an interest, Q-85); parks and viewpoints both have
 * many active places, so it always has candidates.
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
  const edits: QuickEdit[] = []
  const limit = longest > 10 ? 10 : 5
  if (longest > limit) edits.push({ id: 'walking', text: t.editor.quickEdits.walking(limit) })
  if (interests.length > 1) {
    const count = (code: Category) =>
      visits.filter((s) => route.places[String(s.place_id)]?.category_code === code).length
    const most = [...interests].sort((a, b) => count(b) - count(a))[0]
    if (count(most) > 0) edits.push({ id: 'category', text: t.editor.quickEdits.fewer(name(most)) })
  } else {
    const other = interests[0] === 'park' ? 'viewpoint' : 'park'
    edits.push({ id: 'category', text: t.editor.quickEdits.more(name(other)) })
  }
  const budget = Number(route.trip.budget_try)
  const total = Number(route.route.total_cost_try)
  const over = total > budget
  const amount = over
    ? Math.ceil(total / 500) * 500
    : Math.max(500, Math.floor((budget * 0.8) / 500) * 500)
  // Only in the edit's own direction: never a higher budget for a route that fits (a budget under
  // 500 TL would get 500), never a lower one for a route over it (#219 re-review, Celil).
  const rightWay = over ? amount > budget : amount < budget
  if (Number.isFinite(budget) && Number.isFinite(total) && rightWay)
    edits.push({ id: 'budget', text: t.editor.quickEdits.budget(String(amount)) })
  return edits
}
