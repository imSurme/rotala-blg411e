import { withSession } from '@/auth/session'
import { en } from '@/i18n/en'
import type { components } from './schema'
import { hasItinerary, type StoredRoute } from './savedRoutes'
import { CONNECTION_FAILED, readJson, request, detailMessage } from './http'

type Models = components['schemas']
export type Details = Models['VisitDetails']
export type Match = Models['PlaceMatch']
export type Change =
  | { type: 'move'; direction: 'up' | 'down'; place: number }
  | { type: 'remove'; place: number }
  | { type: 'add'; day: number; place: number }
export type Problem = { ok: false; message: string; reload: boolean }
export type Result<T> = { ok: true; data: T } | Problem

/** Keep HTTP errors and version conflicts visible, and drop stale sessions. FR-14, FR-63. */
export async function send<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  url: string,
  valid: (value: T) => boolean,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Result<T>> {
  const { current, result } = await withSession(async (token) => {
    const res = await request(method, url, { token, body, signal })
    if (!res) return { ok: false as const, message: CONNECTION_FAILED, reload: false }
    const value = await readJson(res)
    if (res.ok && value && valid(value as T)) return { ok: true as const, data: value as T }
    const field = (value as { detail?: { msg?: unknown }[] } | null)?.detail?.[0]?.msg
    return {
      ok: false as const,
      loginNeeded: res.status === 401,
      reload: [404, 409].includes(res.status),
      message: res.status === 422 && typeof field === 'string' ? field : detailMessage(value),
    }
  })
  return current ? result : { ok: false, message: en.messages.logInAgain, reload: true }
}
export const routeUrl = (route: StoredRoute) => '/api/v1/routes/' + encodeURIComponent(route.id)

/** FR-55. Ask for the price and hours of this visit, never a global estimate. */
export function getVisit(route: StoredRoute, id: number) {
  return send<Details>(
    'GET',
    routeUrl(route) + '/places/' + id,
    (v) => v.place_id === id && Array.isArray(v.hours?.intervals) && !!v.current_fee,
  )
}
/**
 * FR-52. The API accepts exactly one filter. With a route, its own places are left out; the trip
 * form searches before there is one (CR-19).
 */
export function searchPlaces(
  route: StoredRoute | null,
  filter: { q: string } | { category: string },
) {
  const query = new URLSearchParams({ ...(route && { route_id: route.id }), ...filter })
  return send<Models['PlaceSearchResult']>('GET', '/api/v1/places/search?' + query, (v) =>
    Array.isArray(v.places),
  )
}
/** FR-50–53. Mutation replies are the complete recalculated itinerary. */
export function changeVisit(route: StoredRoute, edit: Change) {
  const url = routeUrl(route) + '/visits',
    version = route.version
  const valid = (v: StoredRoute) => hasItinerary(v) && v.id === route.id && v.version > version
  if (edit.type === 'remove')
    return send('DELETE', url + '/' + edit.place + '?version=' + version, valid)
  if (edit.type === 'move')
    return send('POST', url + '/' + edit.place + '/move', valid, {
      version,
      direction: edit.direction,
    } satisfies Models['VisitMove'])
  return send('POST', url, valid, {
    version,
    day: edit.day,
    place_id: edit.place,
  } satisfies Models['VisitAdd'])
}
/** FR-81. Marks a visit as visited or takes the mark back; the route and its version stay. */
export function markVisited(route: StoredRoute, place: number, visited: boolean) {
  return send<Models['VisitedPlaces']>(
    visited ? 'PUT' : 'DELETE',
    `${routeUrl(route)}/visited/${place}`,
    (v) => Array.isArray(v.place_ids),
  )
}
