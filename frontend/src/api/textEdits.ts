import { language } from '@/i18n'

import { hasItinerary, type StoredRoute } from './savedRoutes'
import type { components } from './schema'
import { routeUrl, send, type Result } from './visits'

type Models = components['schemas']
export type TextEditChange = Models['TextEditChange']
export type TextEditNotice = Models['TextEditNotice']
export type TextEditRejected = Models['TextEditRejected']
export type TextEditResult =
  | Models['TextEditApplied']
  | Models['TextEditUnchanged']
  | Models['TextEditClarification']
  | TextEditRejected
/** The sentence, or the answer to a question with the sentence and the question it belongs to. */
export type TextEditSentence = Omit<Models['TextEditRequest'], 'version' | 'language'>

/** The longest sentence the API accepts (NFR-12). */
export const MAX_SENTENCE = 1000

/**
 * Edits a route with a sentence (contract in #149). The answer is one of four results; only
 * `applied` carries a route, which must be the next version of this one. Every other answer, such
 * as 409, 429 or 503, is a problem with the API's own message. The interface's language goes
 * with it: the API asks its questions and writes new explanations in it (FR-49, NFR-31, CR-05).
 * Implements FR-44 to FR-46, FR-63 and NFR-04.
 */
export function editByText(
  route: StoredRoute,
  sentence: TextEditSentence,
): Promise<Result<TextEditResult>> {
  const body: Models['TextEditRequest'] = {
    version: route.version,
    ...sentence,
    language: language(),
  }
  return send<TextEditResult>(
    'POST',
    routeUrl(route) + '/text-edits',
    (v) => isResult(v, route),
    body,
  )
}

function isResult(value: TextEditResult, before: StoredRoute): boolean {
  switch (value.status) {
    case 'applied':
      return (
        hasItinerary(value.route) &&
        value.route.id === before.id &&
        value.route.version > before.version &&
        Array.isArray(value.changes) &&
        Array.isArray(value.notices)
      )
    case 'unchanged':
      return Array.isArray(value.notices)
    case 'clarification':
      return typeof value.question === 'string' && Array.isArray(value.options)
    case 'rejected':
      return Array.isArray(value.supported_changes)
    default:
      return false
  }
}
