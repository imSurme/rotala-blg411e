import type { components } from './schema'
import type { StoredRoute } from './savedRoutes'
import { routeUrl, send, type Result } from './visits'

type Models = components['schemas']
/** A suggestion, or the reason there is none, for every leg between two visits (FR-69). */
export type RouteTransit = Models['RouteTransit']
export type TransitLeg = Models['TransitLeg']
export type TransitSuggestion = Models['TransitSuggestion']
export type TransitLine = Models['TransitLine']

export type TransitLoader = (route: StoredRoute) => Promise<Result<RouteTransit>>

/**
 * Public transport suggestions for the legs of a route, from Google Routes through the API.
 * Information only: the route itself never changes. Implements FR-69 (R17, #177).
 */
export const getTransit: TransitLoader = (route) =>
  send<RouteTransit>(
    'GET',
    routeUrl(route) + '/transit',
    (v) => typeof v.available === 'boolean' && Array.isArray(v.legs),
  )
