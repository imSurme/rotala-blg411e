import type { Language } from '@/i18n'

import type { StoredRoute } from './savedRoutes'
import type { components } from './schema'
import { routeUrl, send, type Result } from './visits'

type Models = components['schemas']
/** The explanations that were written in the other language, each with its translation. */
export type ExplanationTranslations = Models['ExplanationTranslations']

export type ExplanationsLoader = (
  route: StoredRoute,
  language: Language,
) => Promise<Result<ExplanationTranslations>>

/**
 * The route's explanations in `language`. The API translates each text once and then keeps it, so
 * this can take some seconds the first time; the route itself never changes. Implements FR-24 and
 * NFR-31 (CR-26).
 */
export const getExplanations: ExplanationsLoader = (route, language) =>
  send<ExplanationTranslations>(
    'POST',
    routeUrl(route) + '/explanations',
    (v) =>
      Array.isArray(v.translations) &&
      v.translations.every((t) => typeof t?.original === 'string' && typeof t.text === 'string'),
    { language } satisfies Models['ExplanationRequest'],
  )
