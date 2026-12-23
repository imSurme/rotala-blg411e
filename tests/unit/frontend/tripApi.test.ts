/**
 * Sending the trip request to `POST /api/v1/routes` (WBS-3.2, contract in #41). Tests FR-18 and
 * FR-20; the 422 messages are those of SC-05 (tests/acceptance/features/trip_request.feature).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  CONNECTION_FAILED,
  LOGIN_NEEDED,
  SOMETHING_WENT_WRONG,
  submitTripRequest,
} from '@/api/trips'
import { chooseLanguage } from '@/i18n'
import type { TripRequest } from '@/trip/types'

const FILLED: TripRequest = {
  start_date: '2026-12-20',
  day_count: 2,
  budget_try: '3000',
  budget_level: 'mid_range',
  pace: 'relaxed',
  visitor_type: 'citizen',
  transport_mode: 'transit',
  interests: ['museum', 'viewpoint'],
}

const EMPTY: TripRequest = {
  start_date: '',
  day_count: null,
  budget_try: '  ',
  budget_level: '',
  pace: '',
  visitor_type: 'foreign',
  transport_mode: 'driving',
  interests: [],
}

function stubFetch(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>()
  if (response instanceof Error) fetchMock.mockRejectedValue(response)
  else fetchMock.mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
  chooseLanguage('en')
  localStorage.clear()
})

describe('submitTripRequest', () => {
  it('posts the trip request as JSON with the access token (FR-18)', async () => {
    const fetchMock = stubFetch(json(201, {}))

    await submitTripRequest(FILLED, 'the-token')

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/routes')
    expect(init?.method).toBe('POST')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
    expect(JSON.parse(String(init?.body))).toEqual({
      start_date: '2026-12-20',
      day_count: 2,
      budget_try: '3000',
      budget_level: 'mid_range',
      pace: 'relaxed',
      visitor_type: 'citizen',
      transport_mode: 'transit',
      interests: ['museum', 'viewpoint'],
      language: 'en',
    })
  })

  it('sends the chosen language for the explanations (FR-24, NFR-31)', async () => {
    const fetchMock = stubFetch(json(201, {}))
    chooseLanguage('tr')

    await submitTripRequest(FILLED, 'the-token')

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).language).toBe('tr')
  })

  it('leaves empty fields out so the API names them as missing (#41 Q3)', async () => {
    const fetchMock = stubFetch(json(422, { detail: [] }))

    await submitTripRequest(EMPTY, 'the-token')

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      visitor_type: 'foreign',
      transport_mode: 'driving',
      interests: [],
      language: 'en',
    })
  })

  it('sends a budget typed with a decimal comma with a decimal point', async () => {
    const fetchMock = stubFetch(json(201, {}))

    await submitTripRequest({ ...FILLED, budget_try: ' 3000,50 ' }, 'the-token')

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).budget_try).toBe('3000.50')
  })

  it('sends no Authorization header without a token', async () => {
    const fetchMock = stubFetch(json(401, { detail: 'Not authenticated' }))

    await submitTripRequest(FILLED, null)

    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).has('Authorization')).toBe(false)
  })

  it('names the created route, so the app can open it (UC-03 step 9)', async () => {
    stubFetch(json(201, { id: 'the-route', status: 'draft' }))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: true,
      routeId: 'the-route',
    })
  })

  it.each([
    ['no id', () => json(201, {})],
    ['an id that is not a text', () => json(201, { id: 7 })],
    ['an empty id', () => json(201, { id: '' })],
    ['no JSON', () => new Response('<html></html>', { status: 201 })],
  ])('reports a created route without its id for an answer with %s', async (_, answer) => {
    stubFetch(answer())

    // Not a failure: the draft is stored, and planning again would use up the daily limit.
    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({ ok: true, routeId: null })
  })

  it('names the interests when too few places match them for the trip (FR-22)', async () => {
    const msg =
      'Too few places match your interests for a 2-day trip. Choose more interests or fewer days.'
    stubFetch(json(422, { detail: [{ type: 'too_few_places', loc: ['body', 'interests'], msg }] }))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: { interests: msg },
    })
  })

  it('says when the traveler can plan again at the daily limit (FR-29)', async () => {
    const detail =
      'You have planned 5 routes today. You can plan again after midnight, Istanbul time.'
    stubFetch(
      new Response(JSON.stringify({ detail }), {
        status: 429,
        headers: { 'Content-Type': 'application/json', 'Retry-After': '3600' },
      }),
    )

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: detail,
    })
  })

  it("shows the API's message next to each invalid field (FR-20, SC-05)", async () => {
    stubFetch(
      json(422, {
        detail: [
          {
            type: 'start_date_in_past',
            loc: ['body', 'start_date'],
            msg: 'The start date cannot be in the past',
          },
          {
            type: 'interests_empty',
            loc: ['body', 'interests'],
            msg: 'Choose at least one interest',
          },
        ],
      }),
    )

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {
        start_date: 'The start date cannot be in the past',
        interests: 'Choose at least one interest',
      },
    })
  })

  it("shows the API's message when no route can be planned now (NFR-04)", async () => {
    const detail = 'Rotala could not plan a route right now. Please try again in a few minutes.'
    stubFetch(json(503, { detail }))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: detail,
    })
  })

  it('asks the traveler to log in again when the token has expired (FR-14, UC-02 A3)', async () => {
    const fetchMock = stubFetch(json(401, { detail: 'Not authenticated' }))

    expect(await submitTripRequest(FILLED, 'an-expired-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: LOGIN_NEEDED,
      loginNeeded: true,
    })
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Authorization')).toBe(
      'Bearer an-expired-token',
    )
  })

  it('asks the traveler to log in when there is no token (FR-14)', async () => {
    stubFetch(json(401, { detail: 'Not authenticated' }))

    expect(await submitTripRequest(FILLED, null)).toEqual({
      ok: false,
      fieldErrors: {},
      message: LOGIN_NEEDED,
      loginNeeded: true,
    })
  })

  it('shows a plain message for a refusal with an empty detail', async () => {
    stubFetch(json(500, { detail: '  ' }))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })

  it('shows a plain message for an answer without a readable message', async () => {
    stubFetch(new Response('<html>Bad gateway</html>', { status: 502 }))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })

  it('shows a plain message when the API cannot be reached', async () => {
    stubFetch(new TypeError('Failed to fetch'))

    expect(await submitTripRequest(FILLED, 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: CONNECTION_FAILED,
    })
  })
})

it('sends the optional accommodation and its name (FR-18)', async () => {
  const fetcher = stubFetch(json(201, { id: 'draft' }))
  const accommodation = { lat: 41.02, lon: 28.96, name: 'Hotel' }
  await submitTripRequest({ ...FILLED, accommodation }, null)
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body)).accommodation).toEqual(accommodation)
})
