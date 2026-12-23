/**
 * The texts of a text edit's codes (#149, CR-16): the summary of the changes (FR-48), the notices
 * (BR-13) and the refusals (FR-46). The API sends codes, never texts; the sentences are in `@/i18n`.
 */
import type { TextEditChange, TextEditNotice, TextEditRejected } from '@/api/textEdits'
import { texts } from '@/i18n'
import { formatLira } from '@/trip/summary'

/** "Budget set to ₺8,000.", one sentence per change. Implements FR-48 and CR-16. */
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
    case 'move_place':
      return t.edits.moved(place, change.day ?? null)
    case 'swap_days':
      return t.edits.swappedDays(change.day ?? null, change.other_day ?? null)
    case 'replace_place':
      return t.edits.replaced(change.replaced_place_name ?? t.edits.place, place)
    case 'set_pace':
      return t.edits.pace(change.pace)
    case 'set_budget_level':
      return t.edits.budgetLevel(change.budget_level)
    case 'set_accommodation_stop':
      return t.edits.accommodation(
        change.accommodation_enabled,
        change.accommodation_when,
        change.day ?? null,
      )
    case 'set_day_hours':
      return t.edits.dayHours(change.start_time ?? null, change.end_time ?? null, change.day ?? null)
    case 'set_visit_duration':
      return t.edits.visitDuration(place, change.minutes ?? null)
    case 'set_visitor_type':
      return t.edits.visitorType(change.visitor_type)
    case 'set_start_date':
      return t.edits.startDate(change.start_date ?? null)
    case 'set_transit_modes':
      return t.edits.transitModes(change.transit_modes, change.transport_mode ?? null)
    case 'set_meal_times':
      return t.edits.mealTimes(
        change.lunch_time ?? null,
        change.dinner_time ?? null,
        change.minutes ?? null,
        change.day ?? null,
      )
    default:
      return t.editor.updated
  }
}

const CAUSED_WARNINGS: ReadonlySet<TextEditNotice['code']> = new Set([
  'budget_exceeded',
  'day_overloaded',
  'day_window_exceeded',
  'place_closed',
])

/** A warning the edit caused, not a part of the request that changed nothing (FR-42, CR-16). */
export const isWarning = (notice: TextEditNotice) => CAUSED_WARNINGS.has(notice.code)

/**
 * What a part of the request did not change, and why, or a warning the edit caused. Implements
 * BR-13, FR-42 and CR-16.
 */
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
    case 'place_already_on_day':
      return t.alreadyOnDay(place, day)
    case 'same_day_swap_ignored':
      return t.sameDaySwap(day)
    case 'no_accommodation':
      return t.noAccommodation
    case 'no_replacement_found':
      return t.noReplacementFound(place)
    case 'day_hours_out_of_range':
      return t.dayHoursOutOfRange
    case 'visit_duration_out_of_range':
      return t.visitDurationOutOfRange(place, notice.minutes ?? null)
    case 'start_date_in_past':
      return t.startDateInPast
    case 'meal_times_out_of_range':
      return t.mealTimesOutOfRange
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
    case 'budget_exceeded':
      return t.overBudget(
        notice.amount_try == null ? null : formatLira(Number(notice.amount_try)),
        notice.at_least ?? false,
      )
    case 'day_overloaded':
      return t.dayOverloaded(day)
    case 'day_window_exceeded':
      return t.dayTooLate(day)
    case 'place_closed':
      return `${texts().warningClosedPlace(place)}.`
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
