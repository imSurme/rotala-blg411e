import type { components } from './schema'
import type { StoredRoute } from './savedRoutes'
import { routeUrl, send, type Result } from './visits'

type Models = components['schemas']
/** A suggestion, or the reason there is none, for every leg between two visits (FR-69). */
export type RouteTransit = Models['RouteTransit']
export type TransitLeg = Models['TransitLeg']
export type TransitSuggestion = Models['TransitSuggestion']
export type TransitLine = Models['TransitLine']

export type TransitLoader = (
  route: StoredRoute,
  signal?: AbortSignal,
) => Promise<Result<RouteTransit>>

/**
 * Public transport suggestions for the legs of a route, from Google Routes through the API, for
 * the version on the page (another version gets 409). `signal` aborts the request when the route
 * changes or the page closes. Information only: the route itself never changes. Implements FR-69
 * (R17, #177).
 */
export const getTransit: TransitLoader = (route, signal) =>
  send<RouteTransit>(
    'GET',
    routeUrl(route) + '/transit?version=' + route.version,
    (v) =>
      typeof v.version === 'number' && typeof v.available === 'boolean' && Array.isArray(v.legs),
    undefined,
    signal,
  )
