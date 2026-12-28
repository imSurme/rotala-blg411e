/** The trip summary on the account page, UI-08 (FR-71; CR-19, #267). */
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { TripSummary } from '@/account/TripSummary'
import { nextTrip } from '@/account/nextTrip'
import type { RouteSummary } from '@/api/savedRoutes'
import { currentSession, saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'

import { fakeToken } from './fakeToken'

const trip = (title: string | null, start_date: string, day_count = 3): RouteSummary => ({
  id: `id-${title ?? 'draft'}`,
  title,
  start_date,
  day_count,
  updated_at: '2026-12-01T10:00:00Z',
  version: 1,
  cover_places: [],
})
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-23T22:30:00Z') }) // 24 Dec, Istanbul
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('scrollTo', vi.fn())
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.useRealTimers()
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('nextTrip', () => {
  it('chooses the saved trip that starts soonest, today included', () => {
    const later = trip('Later', '2027-01-10')
    const soon = trip('Soon', '2026-12-27')
    expect(nextTrip([later, soon, trip('Past', '2026-12-01')], '2026-12-24')).toEqual({
      route: soon,
      daysLeft: 3,
    })
    expect(nextTrip([trip('Today', '2026-12-24')], '2026-12-24')?.daysLeft).toBe(0)
  })

  it('prefers a trip that is going on, up to its last day', () => {
    const now = trip('Now', '2026-12-22', 3)
    expect(nextTrip([trip('Soon', '2026-12-25'), now], '2026-12-24')).toEqual({
      route: now,
      daysLeft: -2,
    })
    expect(nextTrip([now], '2026-12-25')).toBeNull()
  })

  it('counts calendar days over a month and a year', () => {
    expect(nextTrip([trip('New year', '2027-01-01')], '2026-12-24')?.daysLeft).toBe(8)
  })
})

describe('TripSummary', () => {
  function setup() {
    const onOpen = vi.fn()
    const onPlanTrip = vi.fn()
    render(<TripSummary onOpen={onOpen} onPlanTrip={onPlanTrip} />)
    return { onOpen, onPlanTrip, user: userEvent.setup() }
  }

  it('shows the next trip with the days left, by the Istanbul date, and opens it', async () => {
    fetchMock.mockResolvedValue(
      json(200, { saved: [trip('Winter in Istanbul', '2026-12-27')], drafts: [] }),
    )
    const { onOpen, user } = setup()

    expect(await screen.findByRole('heading', { name: 'Winter in Istanbul' })).toBeInTheDocument()
    expect(screen.getByText('3 days left')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Open Winter in Istanbul' }))

    expect(onOpen).toHaveBeenCalledExactlyOnceWith('id-Winter in Istanbul')
  })

  it.each([
    ['2026-12-25', '1 day left'],
    ['2026-12-24', 'Starts today'],
    ['2026-12-23', 'Day 2, today'],
  ])('says when a trip starting on %s is: %s', async (start, text) => {
    fetchMock.mockResolvedValue(json(200, { saved: [trip('Trip', start)], drafts: [] }))
    setup()

    expect(await screen.findByText(text)).toBeInTheDocument()
  })

  it('counts the saved routes, the drafts and the days of the saved routes', async () => {
    fetchMock.mockResolvedValue(
      json(200, {
        saved: [trip('A', '2026-12-27', 3), trip('B', '2026-11-01', 2)],
        drafts: [trip(null, '2026-12-30', 7)],
      }),
    )
    setup()

    const value = async (name: string) => (await screen.findByText(name)).nextSibling?.textContent
    expect(await value('Saved routes')).toBe('2')
    expect(await value('Drafts')).toBe('1')
    expect(await value('Trip days')).toBe('5')
  })

  it('leads to the trip form when no saved trip is ahead', async () => {
    fetchMock.mockResolvedValue(json(200, { saved: [trip('Past', '2026-11-01')], drafts: [] }))
    const { onPlanTrip, user } = setup()

    expect(await screen.findByText('You have no saved trip ahead.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Plan a trip' }))

    expect(onPlanTrip).toHaveBeenCalledOnce()
  })

  it('offers a new try when the list cannot be loaded', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('offline'))
    const { user } = setup()
    fetchMock.mockResolvedValueOnce(json(200, { saved: [], drafts: [] }))

    await user.click(await screen.findByRole('button', { name: 'Try again' }))

    expect(await screen.findByText('You have no saved trip ahead.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('speaks Turkish', async () => {
    fetchMock.mockResolvedValue(json(200, { saved: [trip('Kış', '2026-12-27')], drafts: [] }))
    act(() => chooseLanguage('tr'))
    setup()

    expect(await screen.findByText('3 gün kaldı')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Gezilerim' })).toBeInTheDocument()
  })
})

describe('the account page with the summary', () => {
  it('still logs out and deletes the account when the list fails (FR-13, FR-17)', async () => {
    fetchMock.mockImplementation(async () => json(500, { detail: 'Internal Server Error' }))
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Account' }))

    expect(await screen.findAllByRole('alert')).not.toHaveLength(0)
    expect(screen.getByRole('button', { name: 'Delete my account' })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Log out' }))

    expect(currentSession()).toBeNull()
  })

  it('opens the next trip in the route view', async () => {
    fetchMock.mockImplementation(async (url) =>
      String(url).endsWith('/routes')
        ? json(200, { saved: [trip('Winter', '2026-12-27')], drafts: [] })
        : json(404, { detail: 'Route not found' }),
    )
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Account' }))
    await user.click(await screen.findByRole('button', { name: 'Open Winter' }))

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => url === '/api/v1/routes/id-Winter')).toBe(true),
    )
    expect(screen.getByRole('button', { name: 'My routes' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })
})
