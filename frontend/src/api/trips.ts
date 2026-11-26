import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import { normalizeBudget } from '@/trip/budget'
import type { SubmitResult, TripRequest } from '@/trip/types'

/** Same origin: Vite forwards /api to the backend in development (vite.config.ts). */
const ROUTES_URL = '/api/v1/routes'

export const CONNECTION_FAILED = 'Rotala could not be reached. Check your connection and try again.'
export const LOGIN_NEEDED = 'Please log in to plan your trip.'
export const SOMETHING_WENT_WRONG = 'Something went wrong. Please try again.'

/**
 * The request body of `POST /api/v1/routes` (contract in #41). Empty fields are left out, so the
 * API names them as missing instead of reporting a parsing error (#41, Q3). `interests` is always
 * sent: an empty list gets the SC-05 message. A decimal comma in the budget becomes a point
 * (`normalizeBudget`); the form refuses other formats before sending.
 */
function requestBody(request: TripRequest): Record<string, unknown> {
  const budget = normalizeBudget(request.budget_try) ?? request.budget_try.trim()
  const body: Record<string, unknown> = {
    start_date: request.start_date || undefined,
    day_count: request.day_count ?? undefined,
    budget_try: budget || undefined,
    budget_level: request.budget_level || undefined,
    pace: request.pace || undefined,
    visitor_type: request.visitor_type,
    interests: request.interests,
  }
  return Object.fromEntries(Object.entries(body).filter(([, value]) => value !== undefined))
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json()
  } catch {
    return null
  }
}

/**
 * Sends the trip request and turns the answer into what the form shows: the API's message next
 * to each invalid field (422), the API's own message for other refusals, and a plain message when
 * the API cannot be reached or gives no readable answer. Implements FR-18 and FR-20.
 *
 * `getToken` returns the access token of the logged-in traveler, or null (FR-14).
 */
export async function submitTripRequest(
  request: TripRequest,
  getToken: () => string | null,
): Promise<SubmitResult> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(ROUTES_URL, {
      method: 'POST',
      headers,
      body: JSON.stringify(requestBody(request)),
    })
  } catch {
    return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }
  }

  if (response.ok) return { ok: true }
  if (response.status === 401) return { ok: false, fieldErrors: {}, message: LOGIN_NEEDED }

  const body = await readJson(response)
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(body) }

  const detail = (body as { detail?: unknown } | null)?.detail
  const message = typeof detail === 'string' && detail.trim() ? detail : SOMETHING_WENT_WRONG
  return { ok: false, fieldErrors: {}, message }
}
