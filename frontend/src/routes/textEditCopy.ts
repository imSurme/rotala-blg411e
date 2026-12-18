/**
 * The texts of a text edit's codes (#149): the summary of the changes (FR-48), the notices
 * (BR-13) and the refusals (FR-46). The API sends codes, never texts. A code this page does not
 * know yet gets a plain sentence, so the traveler never sees a code.
 */
import type { TextEditChange, TextEditNotice, TextEditRejected } from '@/api/textEdits'
import { formatLira } from '@/trip/summary'
import { INTERESTS, type Interest } from '@/trip/types'

/** "Museums". */
const kind = (category: Interest | null | undefined) =>
  INTERESTS.find((i) => i.value === category)?.label ?? 'Places of this kind'
const lower = (text: string) => text[0].toLowerCase() + text.slice(1)
const count = (n: number, unit: string) => `${n} ${unit}${n === 1 ? '' : 's'}`

/** "Budget set to ₺8,000.", one sentence per change. Implements FR-48. */
export function changeText(change: TextEditChange): string {
  const place = change.place_name ?? 'A place'
  switch (change.type) {
    case 'set_budget':
      return change.budget_try == null
        ? 'Budget changed.'
        : `Budget set to ${formatLira(Number(change.budget_try))}.`
    case 'set_day_count':
      return change.day_count == null
        ? 'Number of days changed.'
        : `The trip is now ${count(change.day_count, 'day')}.`
    case 'set_category_weight': {
      const places = lower(kind(change.category))
      if (change.weight === 0) return `No ${places}.`
      return change.weight === 2 ? `More ${places}.` : `The usual number of ${places}.`
    }
    case 'set_max_walking':
      return change.minutes == null
        ? 'Walking limit changed.'
        : `Walks of at most ${count(change.minutes, 'minute')}.`
    case 'add_place':
      return `${place} added${change.day == null ? '' : ` to day ${change.day}`}.`
    case 'remove_place':
      return `${place} removed.`
    default:
      return 'Your trip was updated.'
  }
}

/** What a part of the request did not change, and why. Implements BR-13. */
export function noticeText(notice: TextEditNotice): string {
  const place = notice.place_name ?? 'The place'
  const day = notice.day == null ? null : `day ${notice.day}`
  switch (notice.code) {
    case 'walking_limit_ignored':
      return `${notice.minutes == null ? 'That walking limit' : `A limit of ${count(notice.minutes, 'minute')}`} was not used: walks are never longer than 20 minutes.`
    case 'place_already_in_route':
      return `${place} is already in your route.`
    case 'place_not_in_route':
      return `${place} is not in your route.`
    case 'category_not_an_interest':
      return `${kind(notice.category)} are not one of your interests, so nothing changed for them.`
    case 'last_visit_of_day':
      return `${place} is the only visit of ${day ?? 'its day'}, so it stays. Add another place first or plan fewer days.`
    case 'day_full':
      return `${day ? `Day ${notice.day}` : 'That day'} is full, so nothing more can be added to it.`
    case 'route_full':
      return 'Every day is full, so nothing more can be added.'
    case 'required_place_unavailable':
      // Also sent while the place is still in the route (Q-90), so this never says it was left out.
      return `${place} is a place you asked for, but there is no room for it or it is not open on your dates.`
    case 'day_does_not_fit':
      return `${day ? `Day ${notice.day}` : 'A day'} would be too long, so the change was not made.`
    case 'gaps_not_filled':
      return 'The free time was not filled with other places. You can add places yourself.'
    case 'too_few_places':
      return 'There are not enough places for this number of days. Plan fewer days or keep more kinds of places.'
    case 'required_places_do_not_fit':
      return 'You asked to keep more places than the days can hold. Remove a place or plan more days.'
    case 'place_moved_to_another_day':
      return `${place} could not stay on the day you named and is now planned on ${day ?? 'another day'}.`
    default:
      return 'A part of your request changed nothing.'
  }
}

/** Why a request was refused. Implements FR-46. */
export function rejectionText(answer: TextEditRejected): string {
  const named = answer.place_name ? ` “${answer.place_name}”` : ''
  switch (answer.reason) {
    case 'unsupported':
      return 'This kind of change is not supported yet.'
    case 'not_understood':
      return 'Rotala did not understand the request.'
    case 'unknown_place':
      return `No place called${named || ' that'} was found. Search for it to add it yourself.`
    case 'ambiguous_place':
      return `Several places match${named || ' that name'}. Search for the one you mean.`
    case 'days_out_of_range':
      return 'A trip has 1 to 7 days.'
    default:
      return 'Rotala could not make this change.'
  }
}

const SUPPORTED: Record<TextEditChange['type'], string> = {
  set_budget: 'the budget',
  set_day_count: 'the number of days',
  set_category_weight: 'more or fewer of a kind of place',
  set_max_walking: 'the walking limit',
  add_place: 'adding a place',
  remove_place: 'removing a place',
}

/** "the budget, adding a place", without the changes this page has no name for. FR-46. */
export function supportedText(changes: readonly TextEditChange['type'][]): string {
  return changes.flatMap((c) => SUPPORTED[c] ?? []).join(', ')
}
