import type { components } from './schema'
import type { StoredRoute } from './savedRoutes'
import { routeUrl, send, type Result } from './visits'

/** The way along the streets of a day's walks and drives, for the legs that have one (CR-20). */
export type DayPaths = components['schemas']['DayPaths']

export type PathsLoader = (
  route: StoredRoute,
  day: number,
  signal?: AbortSignal,
) => Promise<Result<DayPaths>>

/**
 * The ways of one day's legs, from OpenRouteService through the API, for the version on the page.
 * `signal` aborts the request when the day or the route changes. Information only: the route
 * itself never changes. Implements FR-80 (CR-20).
 */
export const getPaths: PathsLoader = (route, day, signal) =>
  send<DayPaths>(
    'GET',
    `${routeUrl(route)}/paths?version=${route.version}&day=${day}`,
    (v) =>
      typeof v.version === 'number' &&
      typeof v.day_number === 'number' &&
      Array.isArray(v.legs) &&
      v.legs.every(
        (leg) =>
          typeof leg?.to_position === 'number' && Array.isArray(leg.path) && leg.path.length > 1,
      ),
    undefined,
    signal,
  )
