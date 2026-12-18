import type { RouteWarning } from '@/api/savedRoutes'
import { texts } from '@/i18n'
import { en } from '@/i18n/en'

/** The English text of each warning code; the texts are in `@/i18n`. */
export const WARNING_TEXTS: Readonly<Record<string, string>> = en.warnings

/**
 * A warning as plain text. A closed visit names its place ("Museum C is closed at the planned
 * time"): the code means the visit is outside the place's hours on that date, which can also be an
 * open day (FR-34). A code this table does not know yet still gets a plain text. Implements FR-58.
 */
export function warningText(
  warning: Pick<RouteWarning, 'code'>,
  context: { placeName?: string } = {},
): string {
  const t = texts()
  if (warning.code === 'PLACE_CLOSED' && context.placeName) {
    return t.warningClosedPlace(context.placeName)
  }
  return (t.warnings as Record<string, string>)[warning.code] ?? t.warningOther
}
