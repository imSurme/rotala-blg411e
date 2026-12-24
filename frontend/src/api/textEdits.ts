import { language } from '@/i18n'

import { hasItinerary, type StoredRoute } from './savedRoutes'
import type { components } from './schema'
import { routeUrl, send, type Result } from './visits'

type Models = components['schemas']
export type ChatTurn = Models['ChatTurn']
export type SuggestedPlace = Models['SuggestedPlace']
export type TextEditChange = Models['TextEditChange']
export type TextEditNotice = Models['TextEditNotice']
export type TextEditReply = Models['TextEditReply']
export type TextEditRejected = Models['TextEditRejected']
export type TextEditResult =
  | Models['TextEditApplied']
  | Models['TextEditUnchanged']
  | TextEditReply
  | Models['TextEditClarification']
  | TextEditRejected
/** The message, optional chat history, or the answer to a clarification question. */
export type TextEditSentence = Omit<Models['TextEditRequest'], 'version' | 'language'>

/** The longest sentence the API accepts (NFR-12). */
export const MAX_SENTENCE = 1000

/**
 * Chats with Rotala AI or edits a route in natural language (CR-16, FR-44 to FR-49).
 * Only `applied` carries a new route version; `reply` carries a grounded conversational response
 * with DB-verified suggested places and follow-up chips.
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

/** Takes back the last assistant edit; the answer is the route's next version (CR-16, FR-63). */
export function undoTextEdit(route: StoredRoute): Promise<Result<StoredRoute>> {
  return send<StoredRoute>(
    'POST',
    routeUrl(route) + '/text-edits/undo',
    (v) => hasItinerary(v) && v.id === route.id && v.version > route.version,
    { version: route.version } satisfies Models['TextEditUndo'],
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
    case 'reply':
      return (
        typeof value.reply === 'string' &&
        Array.isArray(value.suggested_places) &&
        Array.isArray(value.options)
      )
    case 'clarification':
      return typeof value.question === 'string' && Array.isArray(value.options)
    case 'rejected':
      return Array.isArray(value.supported_changes)
    default:
      return false
  }
}
