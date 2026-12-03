/**
 * The route view, UI-03 (WBS-8.1). Tests FR-54, FR-58, FR-59, FR-60 and FR-15; UC-04; US-21;
 * route_view.feature (@SC-01, warnings as text).
 */
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { RouteResult, StoredRoute } from '@/api/savedRoutes'
import { RouteView } from '@/routes/RouteView'
import type { SubmitResult } from '@/trip/types'

import { STORED } from './storedRoute'

type Load = () => Promise<RouteResult>
type Save = (route: StoredRoute, title: string) => Promise<SubmitResult>

function setup({
  load = vi.fn<Load>().mockResolvedValue({ ok: true, route: STORED }),
  save = vi.fn<Save>().mockResolvedValue({ ok: true }),
}: { load?: ReturnType<typeof vi.fn<Load>>; save?: ReturnType<typeof vi.fn<Save>> } = {}) {
  const onBack = vi.fn()
  render(<RouteView load={load} save={save} onBack={onBack} />)
  return { load, save, onBack, user: userEvent.setup() }
}

const stop = (name: string) => within(screen.getByRole('listitem', { name }))

describe('RouteView', () => {
  it('shows the route with its dates, totals and remaining budget (FR-54)', async () => {
    setup()

    expect(await screen.findByRole('heading', { name: 'Cultural Istanbul' })).toBeInTheDocument()
    expect(screen.getByText('Sat 26 Dec – Sun 27 Dec · 2 days')).toBeInTheDocument()
    const totals = within(screen.getByRole('region', { name: 'Trip totals' }))
    expect(totals.getByText('At least ₺13,950')).toBeInTheDocument()
    expect(totals.getByText('46 min')).toBeInTheDocument()
    expect(totals.getByText('₺1,050')).toBeInTheDocument()
    expect(
      screen.getByText('Some entry fees are unknown, so the total is only a lower bound'),
    ).toBeInTheDocument()
  })

  it("lists the day's stops with times, legs, costs and explanations; meals have no number (FR-54)", async () => {
    setup()

    expect(await screen.findByRole('tab', { name: 'Day 1 · Sat 26 Dec' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    const mosque = stop('Sultan Ahmed Mosque')
    expect(mosque.getByText('1')).toBeInTheDocument()
    expect(mosque.getByText('Place of worship · 09:06–09:51')).toBeInTheDocument()
    expect(mosque.getByText('From your accommodation · walk 6 min')).toBeInTheDocument()
    expect(mosque.getByText('Free')).toBeInTheDocument()
    expect(mosque.getByText(/An Ottoman landmark/)).toBeInTheDocument()

    expect(stop('Topkapı Palace').getByText('Walk 8 min')).toBeInTheDocument()
    expect(stop('Topkapı Palace').getByText('₺2,400')).toBeInTheDocument()
    expect(stop('Lunch').getByText('12:29–13:29')).toBeInTheDocument()
    expect(stop('Lunch').queryByText('3')).not.toBeInTheDocument()
    expect(stop('İstanbul Arkeoloji Müzeleri').getByText('3')).toBeInTheDocument()
    expect(stop('İstanbul Arkeoloji Müzeleri').getByText('Unknown')).toBeInTheDocument()
    expect(stop('Dinner').getByText('18:00–19:00')).toBeInTheDocument()
  })

  it("shows the day's costs and travel time", async () => {
    setup()

    const day = within(await screen.findByRole('region', { name: 'Day 1 totals' }))
    expect(day.getByText('At least ₺4,400')).toBeInTheDocument()
    expect(day.getByText('21 min')).toBeInTheDocument()
  })

  it('shows every warning as text next to its stop, day or route, never as a code (FR-58, SC-01)', async () => {
    setup()

    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    expect(
      stop('Sultan Ahmed Mosque').getByText('Visits may be restricted during prayer times'),
    ).toBeInTheDocument()
    expect(
      stop('İstanbul Arkeoloji Müzeleri').getByText('Check the opening hours before you go'),
    ).toBeInTheDocument()
    expect(screen.getByText('This day is longer than your pace allows')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/[A-Z]{2,}_[A-Z]/)
  })

  it('switches days and marks estimated legs and places no longer available (FR-32, FR-60)', async () => {
    const { user } = setup()

    await user.click(await screen.findByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))

    expect(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    const tower = stop('Galata Tower')
    expect(
      tower.getByText('From your accommodation · drive 25 min · estimated'),
    ).toBeInTheDocument()
    expect(tower.getByText('This place is currently not available')).toBeInTheDocument()
    expect(screen.queryByRole('listitem', { name: 'Topkapı Palace' })).not.toBeInTheDocument()
  })

  it('saves a draft under a title and shows it again (FR-59)', async () => {
    const draft: StoredRoute = { ...STORED, status: 'draft', title: null, version: 1 }
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, route: draft })
      .mockResolvedValueOnce({
        ok: true,
        route: { ...draft, status: 'saved', title: 'Winter trip', version: 2 },
      })
    const { save, user } = setup({ load })

    expect(await screen.findByRole('heading', { name: 'Draft' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Winter trip')
    await user.click(screen.getByRole('button', { name: 'Save route' }))

    expect(save).toHaveBeenCalledExactlyOnceWith(draft, 'Winter trip')
    expect(await screen.findByRole('heading', { name: 'Winter trip' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
  })

  it('says "Route not found" and leads back to My routes (UC-04 E1)', async () => {
    const { onBack, user } = setup({
      load: vi
        .fn<Load>()
        .mockResolvedValue({ ok: false, fieldErrors: {}, message: 'Route not found' }),
    })

    expect(await screen.findByRole('alert')).toHaveTextContent('Route not found')
    await user.click(screen.getByRole('button', { name: 'Back to My routes' }))

    expect(onBack).toHaveBeenCalledOnce()
  })

  it("shows the selected day's map (FR-56)", async () => {
    const { user } = setup()

    expect(await screen.findByRole('region', { name: 'Map of day 1' })).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))

    expect(screen.getByRole('region', { name: 'Map of day 2' })).toBeInTheDocument()
  })
})
