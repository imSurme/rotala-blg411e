/**
 * The texts of a text edit's codes (#149): the summary of the changes (FR-48), the notices
 * (BR-13) and the refusals (FR-46). The API sends codes, never texts; the sentences are in `@/i18n`. A code this page does not
 * know yet gets a plain sentence, so the traveler never sees a code.
 */
import type { TextEditChange, TextEditNotice, TextEditRejected } from '@/api/textEdits'
import { texts } from '@/i18n'
import { formatLira } from '@/trip/summary'

/** "Budget set to ₺8,000.", one sentence per change. Implements FR-48. */
export function changeText(change: TextEditChange): string {
  const t = texts()
  const place = change.place_name ?? t.edits.place
  switch (change.type) {
    case 'set_budget':
      return t.edits.budget(
        change.budget_try == null ? null : formatLira(Number(change.budget_try)),
      )
    case 'set_day_count':
      return t.edits.dayCount(change.day_count ?? null)
    case 'set_category_weight':
      return t.edits.category(change.category, change.weight)
    case 'set_max_walking':
      return t.edits.walking(change.minutes ?? null)
    case 'add_place':
      return t.edits.added(place, change.day ?? null)
    case 'remove_place':
      return t.edits.removed(place)
    default:
      return t.editor.updated
  }
}

/** What a part of the request did not change, and why. Implements BR-13. */
export function noticeText(notice: TextEditNotice): string {
  const t = texts().editNotices
  const place = notice.place_name ?? t.place
  const day = notice.day ?? null
  switch (notice.code) {
    case 'walking_limit_ignored':
      return t.walkingLimit(notice.minutes ?? null)
    case 'place_already_in_route':
      return t.alreadyInRoute(place)
    case 'place_not_in_route':
      return t.notInRoute(place)
    case 'category_not_an_interest':
      return t.notAnInterest(notice.category)
    case 'last_visit_of_day':
      return t.lastVisit(place, day)
    case 'day_full':
      return t.dayFull(day)
    case 'route_full':
      return t.routeFull
    case 'required_place_unavailable':
      return t.requiredUnavailable(place)
    case 'day_does_not_fit':
      return t.dayDoesNotFit(day)
    case 'gaps_not_filled':
      return t.gapsNotFilled
    case 'too_few_places':
      return t.tooFewPlaces
    case 'required_places_do_not_fit':
      return t.requiredDoNotFit
    case 'place_moved_to_another_day':
      return t.movedToAnotherDay(place, day)
    default:
      return t.other
  }
}

/** Why a request was refused. Implements FR-46. */
export function rejectionText(answer: TextEditRejected): string {
  const t = texts().rejections
  const name = answer.place_name ?? null
  switch (answer.reason) {
    case 'unsupported':
      return t.unsupported
    case 'not_understood':
      return t.notUnderstood
    case 'unknown_place':
      return t.unknownPlace(name)
    case 'ambiguous_place':
      return t.ambiguousPlace(name)
    case 'days_out_of_range':
      return t.daysOutOfRange
    default:
      return t.other
  }
}

/** "the budget, adding a place", without the changes this page has no name for. FR-46. */
export function supportedText(changes: readonly TextEditChange['type'][]): string {
  return changes.flatMap((c) => texts().supported[c] ?? []).join(', ')
}
