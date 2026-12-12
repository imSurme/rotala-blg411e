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

/** Gives a saved route a new title, based on the version shown. Implements FR-61 and FR-63. */
export async function renameRoute(
  route: RouteSummary,
  title: string,
  token: string | null,
): Promise<SubmitResult> {
  const response = await request('PATCH', `${ROUTES_URL}/${route.id}`, {
    body: { version: route.version, title },
    token,
  })
  return response?.ok ? { ok: true } : failure(response)
}

/** Deletes a saved route, based on the version shown. Implements FR-62 and FR-63. */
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
