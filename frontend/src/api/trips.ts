import type { PostBody } from '@/api/contract'
import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import { CONNECTION_FAILED, detailMessage, postJson, readJson } from '@/api/http'
import { language } from '@/i18n'
import { en } from '@/i18n/en'
import { normalizeBudget } from '@/trip/budget'
import type { SubmitResult, TripRequest } from '@/trip/types'

/** A path on the API; `postJson` puts the API's address in front of it (`apiUrl`). */
const ROUTES_URL = '/api/v1/routes'

export { CONNECTION_FAILED, SOMETHING_WENT_WRONG } from '@/api/http'
export const LOGIN_NEEDED = en.messages.loginNeeded

/** The body of `POST /api/v1/routes` as the API's schema describes it (generated, #99). */
type ApiTripRequest = PostBody<typeof ROUTES_URL>

/**
 * Every field of the API's request, each `undefined` while the form leaves it empty. Optional
 * fields (`accommodation`) may be left out here. `visitor_type` may not, although the API has a
 * default for it: the generated type lists a field with a default as always present.
 * `npm run typecheck` fails when a field is missing here or the API does not have it.
 */
type TripRequestFields = { [K in keyof ApiTripRequest]: ApiTripRequest[K] | undefined }

/** What is sent: the fields without the empty ones. */
type TripRequestBody = Partial<ApiTripRequest>

/** A planned trip: the id of the new draft, or null when the answer does not name it. */
export type PlanResult = { ok: true; routeId: string | null } | Extract<SubmitResult, { ok: false }>

/**
 * The request body of `POST /api/v1/routes` (contract in #41). Empty fields are left out, so the
 * API names them as missing instead of reporting a parsing error (#41, Q3). `interests` is always
 * sent: an empty list gets the SC-05 message. A decimal comma in the budget becomes a point
 * (`normalizeBudget`); the form refuses other formats before sending. `language` is the
 * interface's language, in which the LLM writes the explanations (FR-24, NFR-31, CR-05).
 */
function requestBody(request: TripRequest): TripRequestBody {
  const budget = normalizeBudget(request.budget_try) ?? request.budget_try.trim()
  const body: TripRequestFields = {
    start_date: request.start_date || undefined,
    day_count: request.day_count ?? undefined,
    budget_try: budget || undefined,
    budget_level: request.budget_level || undefined,
    pace: request.pace || undefined,
    visitor_type: request.visitor_type,
    interests: request.interests,
    accommodation: request.accommodation,
    transport_mode: request.transport_mode,
    required_place_ids: request.required_place_ids?.length ? request.required_place_ids : undefined,
    language: language(),
  }
  // Leaving out the empty fields keeps the body a TripRequestBody.
  return Object.fromEntries(
    Object.entries(body).filter(([, value]) => value !== undefined),
  ) as TripRequestBody
}

/**
 * Sends the trip request and turns the answer into what the form shows: the API's message next
 * to each invalid field (422, also `too_few_places` on the interests), the API's own message for
 * other refusals (the daily limit's 429 says when to plan again, 503 asks to try later), and a
 * plain message when the API cannot be reached or gives no readable answer. A 201 is a success
 * even when its body cannot be read: the draft is stored, and planning again would use up the
 * daily limit (FR-29). Implements FR-18, FR-20, FR-22, FR-27, FR-29 and NFR-04.
 *
 * `token` is the access token of the session that sends the request, or null (FR-14).
 */
export async function submitTripRequest(
  request: TripRequest,
  token: string | null,
): Promise<PlanResult> {
  const response = await postJson(ROUTES_URL, requestBody(request), token)
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }

  if (response.ok) {
    const route = (await readJson(response)) as { id?: unknown } | null
    return { ok: true, routeId: typeof route?.id === 'string' && route.id ? route.id : null }
  }
  if (response.status === 401) {
    return {
      ok: false,
      fieldErrors: {},
      message: LOGIN_NEEDED,
      loginNeeded: true,
    }
  }

  const body = await readJson(response)
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(body) }

  return { ok: false, fieldErrors: {}, message: detailMessage(body) }
}
