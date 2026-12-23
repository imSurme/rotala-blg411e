import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import type { components } from '@/api/schema'
import {
  CONNECTION_FAILED,
  SOMETHING_WENT_WRONG,
  detailMessage,
  readJson,
  request,
} from '@/api/http'
import type { SubmitResult } from '@/trip/types'

const ROUTES_URL = '/api/v1/routes'

/** One row of "My routes" (`RouteSummary` in the API's schema, #71); `title` is null for a draft. */
export type RouteSummary = components['schemas']['RouteSummary']

/** The traveler's saved routes and drafts (`MyRoutes` in the API's schema). */
export type MyRoutes = components['schemas']['MyRoutes']

/** A stop of a day: a visit to a place or a meal break. Minutes count from midnight of the trip
 * day (above 1440 is the next night); `cost_try` is lira as a decimal string, null when unknown. */
export type RouteStop = components['schemas']['RouteStop']

/** A finding as a code, for a stop (`day` and `position`), a day (`day`) or the route. */
export type RouteWarning = components['schemas']['RouteWarning']

export type StoredPlace = components['schemas']['StoredPlace']

/** A route as stored, with its trip and the places it visits by `place_id` (#71). */
export type StoredRoute = components['schemas']['StoredRoute']

export type RouteResult = { ok: true; route: StoredRoute } | Extract<SubmitResult, { ok: false }>

export type RoutesResult = { ok: true; routes: MyRoutes } | Extract<SubmitResult, { ok: false }>

/**
 * A failed answer as the pages show it: 401 asks for a login; 409 (changed elsewhere, FR-63) and
 * 404 (deleted elsewhere) ask for a reload, with the API's message.
 */
async function failure(response: Response | null): Promise<Extract<SubmitResult, { ok: false }>> {
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }
  if (response.status === 401) return { ok: false, fieldErrors: {}, loginNeeded: true }
  const body = await readJson(response)
  if (response.status === 409) {
    return { ok: false, fieldErrors: {}, message: detailMessage(body), conflict: true }
  }
  if (response.status === 404) {
    return { ok: false, fieldErrors: {}, message: detailMessage(body), notFound: true }
  }
  if (response.status === 422) {
    const fieldErrors = fieldErrorsFrom422(body)
    if (fieldErrors.title) return { ok: false, fieldErrors }
    // Other 422s name the path or query, e.g. `route_not_saved` for a draft (Q-65).
    const first = (body as { detail?: { msg?: unknown }[] } | null)?.detail?.[0]?.msg
    return {
      ok: false,
      fieldErrors: {},
      message: typeof first === 'string' ? first : SOMETHING_WENT_WRONG,
    }
  }
  return { ok: false, fieldErrors: {}, message: detailMessage(body) }
}

function isSummary(value: unknown): value is RouteSummary {
  const row = value as Partial<RouteSummary> | null
  return (
    typeof row?.id === 'string' &&
    (row.title === null || typeof row.title === 'string') &&
    typeof row.start_date === 'string' &&
    typeof row.day_count === 'number' &&
    typeof row.updated_at === 'string' &&
    typeof row.version === 'number'
  )
}

/** The traveler's saved routes and drafts, each most recently changed first. Implements FR-60. */
export async function listRoutes(token: string | null): Promise<RoutesResult> {
  const response = await request('GET', ROUTES_URL, { token })
  if (!response || !response.ok) return failure(response)
  const body = (await readJson(response)) as Partial<MyRoutes> | null
  const { saved, drafts } = body ?? {}
  if (Array.isArray(saved) && Array.isArray(drafts) && [...saved, ...drafts].every(isSummary)) {
    return { ok: true, routes: { saved, drafts } }
  }
  return { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
}

/** A route as stored, for the route view. Implements FR-60 and FR-15 ("Route not found"). */
export async function openRoute(id: string, token: string | null): Promise<RouteResult> {
  const response = await request('GET', `${ROUTES_URL}/${id}`, { token })
  return response?.ok ? storedRouteOf(response) : failure(response)
}

/** Reject answers lacking the ordered days, markers or totals needed by UI-03 (FR-54, FR-56). */
export function hasItinerary(route: StoredRoute | null): route is StoredRoute {
  const days = route?.route?.days
  return (
    !!route &&
    typeof route.id === 'string' &&
    Number.isInteger(route.version) &&
    Array.isArray(days) &&
    days.length > 0 &&
    route.trip?.day_count === days.length &&
    Array.isArray(route.day_totals) &&
    route.day_totals.length === days.length &&
    typeof route.transport_try === 'string' &&
    !!route.places &&
    days.every((day, index) => {
      const total = route.day_totals[index]
      return (
        day?.day_number === index + 1 &&
        total?.day_number === day.day_number &&
        typeof total.cost_try === 'string' &&
        typeof total.transport_try === 'string' &&
        Array.isArray(day.stops) &&
        day.stops.every(
          (stop) =>
            stop?.kind === 'meal' ||
            stop?.kind === 'accommodation' ||
            (stop?.kind === 'visit' && stop.place_id != null && !!route.places[stop.place_id]),
        )
      )
    })
  )
}

/** The route in a successful answer. */
async function storedRouteOf(response: Response): Promise<RouteResult> {
  const route = (await readJson(response)) as StoredRoute | null
  return hasItinerary(route)
    ? { ok: true, route }
    : { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
}

/** Sets the title of a route, based on the version shown (FR-63). */
function setTitle(
  route: { id: string; version: number },
  title: string,
  token: string | null,
): Promise<Response | null> {
  return request('PATCH', `${ROUTES_URL}/${route.id}`, {
    body: { version: route.version, title },
    token,
  })
}

/** Gives a saved route a new title. Implements FR-61 and FR-63. */
export async function renameRoute(
  route: RouteSummary,
  title: string,
  token: string | null,
): Promise<SubmitResult> {
  const response = await setTitle(route, title, token)
  return response?.ok ? { ok: true } : failure(response)
}

/**
 * Saves a draft under a title, so it is kept until the traveler deletes it; the answer is the
 * saved route. Implements FR-59 and FR-63.
 */
export async function saveDraft(
  route: { id: string; version: number },
  title: string,
  token: string | null,
): Promise<RouteResult> {
  const response = await setTitle(route, title, token)
  return response?.ok ? storedRouteOf(response) : failure(response)
}

/** Deletes a saved route or a draft, based on the version shown. Implements FR-62 and FR-63. */
export async function deleteRoute(
  route: RouteSummary,
  token: string | null,
): Promise<SubmitResult> {
  const response = await request(
    'DELETE',
    `${ROUTES_URL}/${route.id}?version=${encodeURIComponent(route.version)}`,
    { token },
  )
  return response?.status === 204 ? { ok: true } : failure(response)
}
