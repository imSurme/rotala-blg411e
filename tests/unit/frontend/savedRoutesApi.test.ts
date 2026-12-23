/**
 * Saved routes through the API (WBS-9.2, contract in #71). Tests FR-14, FR-60, FR-61, FR-62 and
 * FR-63; the 409 text is the API's (saved_routes.feature, SC-04).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { CONNECTION_FAILED, SOMETHING_WENT_WRONG } from '@/api/http'
import {
  deleteRoute,
  listRoutes,
  openRoute,
  renameRoute,
  saveDraft,
  type RouteSummary,
} from '@/api/savedRoutes'

import { STORED } from './storedRoute'

function stubFetch(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>()
  if (response instanceof Error) fetchMock.mockRejectedValue(response)
  else fetchMock.mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const CULTURAL: RouteSummary = {
  id: '6a8f3b2e-0000-4000-8000-000000000001',
  title: 'Cultural Istanbul',
  start_date: '2026-12-26',
  day_count: 3,
  updated_at: '2026-11-24T10:00:00Z',
  version: 4,
}
const CHANGED = 'This route was changed elsewhere. Reload to see the latest version.'

afterEach(() => vi.unstubAllGlobals())

describe('listRoutes', () => {
  it('gets the saved routes and drafts with the token (FR-14, FR-60)', async () => {
    const draft = { ...CULTURAL, id: '6a8f3b2e-0000-4000-8000-000000000002', title: null }
    const fetchMock = stubFetch(json(200, { saved: [CULTURAL], drafts: [draft] }))

    expect(await listRoutes('the-token')).toEqual({
      ok: true,
      routes: { saved: [CULTURAL], drafts: [draft] },
    })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/routes')
    expect(init?.method).toBe('GET')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
  })

  it('asks for a login after a 401', async () => {
    stubFetch(json(401, { detail: 'Not authenticated' }))

    expect(await listRoutes('old-token')).toMatchObject({ ok: false, loginNeeded: true })
  })

  it('shows a plain message when the API cannot be reached or answers nonsense', async () => {
    stubFetch(new TypeError('Failed to fetch'))
    expect(await listRoutes('t')).toEqual({
      ok: false,
      fieldErrors: {},
      message: CONNECTION_FAILED,
    })

    stubFetch(json(200, { saved: 'nope' }))
    expect(await listRoutes('t')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })
})

describe('renameRoute', () => {
  it('sends the new title with the version it is based on (FR-61, FR-63)', async () => {
    const fetchMock = stubFetch(json(200, { ...CULTURAL, title: 'Istanbul in winter', version: 5 }))

    expect(await renameRoute(CULTURAL, 'Istanbul in winter', 'the-token')).toEqual({ ok: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${CULTURAL.id}`)
    expect(init?.method).toBe('PATCH')
    expect(JSON.parse(String(init?.body))).toEqual({ version: 4, title: 'Istanbul in winter' })
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
  })

  it("names an invalid title with the API's message", async () => {
    stubFetch(
      json(422, {
        detail: [
          {
            type: 'string_too_long',
            loc: ['body', 'title'],
            msg: 'String should have at most 200 characters',
          },
        ],
      }),
    )

    expect(await renameRoute(CULTURAL, 'x'.repeat(201), 't')).toEqual({
      ok: false,
      fieldErrors: { title: 'String should have at most 200 characters' },
    })
  })

  it('reports a change made elsewhere (FR-63)', async () => {
    stubFetch(json(409, { detail: CHANGED }))

    expect(await renameRoute(CULTURAL, 'New', 't')).toEqual({
      ok: false,
      fieldErrors: {},
      message: CHANGED,
      conflict: true,
    })
  })
})

describe('deleteRoute', () => {
  it('deletes the version that was shown (FR-62, FR-63)', async () => {
    const fetchMock = stubFetch(new Response(null, { status: 204 }))

    expect(await deleteRoute(CULTURAL, 'the-token')).toEqual({ ok: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${CULTURAL.id}?version=4`)
    expect(init?.method).toBe('DELETE')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
  })

  it('reports a change made elsewhere (FR-63)', async () => {
    stubFetch(json(409, { detail: CHANGED }))

    expect(await deleteRoute(CULTURAL, 't')).toMatchObject({
      ok: false,
      conflict: true,
      message: CHANGED,
    })
  })

  it("marks a route that no longer exists, with the API's message, so the list can reload", async () => {
    stubFetch(json(404, { detail: 'Route not found' }))

    expect(await deleteRoute(CULTURAL, 't')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'Route not found',
      notFound: true,
    })
  })

  it("shows the API's message for other refusals", async () => {
    stubFetch(json(422, { detail: [{ msg: 'Only a saved route can be deleted' }] }))

    expect(await deleteRoute(CULTURAL, 't')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'Only a saved route can be deleted',
    })
  })
})

describe('openRoute', () => {
  it('gets one stored route with the token (FR-60)', async () => {
    const fetchMock = stubFetch(json(200, STORED))

    expect(await openRoute(STORED.id, 'the-token')).toEqual({ ok: true, route: STORED })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}`)
    expect(init?.method).toBe('GET')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
  })

  it('shows a plain message for an answer without days, instead of failing on the page', async () => {
    stubFetch(json(200, { id: STORED.id, status: 'saved', title: 'Cultural Istanbul' }))

    expect(await openRoute(STORED.id, 't')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })

  it('says "Route not found" for a route that is not the traveler\'s (FR-15)', async () => {
    stubFetch(json(404, { detail: 'Route not found' }))

    expect(await openRoute(CULTURAL.id, 't')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'Route not found',
      notFound: true,
    })
  })
})

describe('saveDraft', () => {
  it('saves a draft under a title with its version and answers with the saved route (FR-59)', async () => {
    const saved = { ...STORED, title: 'Cultural Istanbul', version: 5 }
    const fetchMock = stubFetch(json(200, saved))

    expect(await saveDraft({ id: STORED.id, version: 4 }, 'Cultural Istanbul', 't')).toEqual({
      ok: true,
      route: saved,
    })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}`)
    expect(init?.method).toBe('PATCH')
    expect(JSON.parse(String(init?.body))).toEqual({ version: 4, title: 'Cultural Istanbul' })
  })

  it('marks a draft changed or deleted elsewhere for a reload (FR-63)', async () => {
    stubFetch(json(409, { detail: CHANGED }))
    expect(await saveDraft(STORED, 'x', 't')).toMatchObject({ ok: false, conflict: true })

    stubFetch(json(404, { detail: 'Route not found' }))
    expect(await saveDraft(STORED, 'x', 't')).toMatchObject({ ok: false, notFound: true })
  })
})

it('refuses incomplete days instead of opening a broken map (FR-54, FR-56)', async () => {
  for (const value of [
    { ...STORED, day_totals: [] },
    { ...STORED, route: { days: [] } },
    { ...STORED, places: null },
  ]) {
    stubFetch(json(200, value))
    expect(await openRoute(STORED.id, 't')).toMatchObject({
      ok: false,
      message: SOMETHING_WENT_WRONG,
    })
  }
})

it('accepts routes containing accommodation stops when opening or applying edits (CR-16)', async () => {
  const withStayStop = structuredClone(STORED)
  withStayStop.route.days[0].stops.push({
    position: 6,
    kind: 'accommodation',
    place_id: null,
    label: 'Return to accommodation',
    arrival_minute: 1150,
    departure_minute: 1150,
    travel_minutes_from_previous: 10,
    travel_mode: 'walking',
    cost_try: '0.00',
    explanation: null,
  })
  stubFetch(json(200, withStayStop))

  expect(await openRoute(STORED.id, 't')).toEqual({ ok: true, route: withStayStop })
})
