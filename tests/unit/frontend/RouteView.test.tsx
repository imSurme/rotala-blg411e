/**
 * The route view, UI-03 (WBS-8.1). Tests FR-54, FR-58, FR-59, FR-60 and FR-15; UC-04; US-21;
 * route_view.feature (@SC-01, warnings as text).
 */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import L from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RouteResult, StoredRoute } from '@/api/savedRoutes'
import { RouteView } from '@/routes/RouteView'

import { STORED, STRAINED } from './storedRoute'

// Public transport suggestions (FR-69) are tested in transit.test.tsx; here they never answer, so
// the page asks the API for nothing else than these tests expect.
vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) })) // tested in streetPaths.test.tsx

afterEach(() => vi.restoreAllMocks())

type Load = () => Promise<RouteResult>
type Save = (route: StoredRoute, title: string) => Promise<RouteResult>

function setup({
  load = vi.fn<Load>().mockResolvedValue({ ok: true, route: STORED }),
  save = vi.fn<Save>().mockResolvedValue({ ok: true, route: STORED }),
}: { load?: ReturnType<typeof vi.fn<Load>>; save?: ReturnType<typeof vi.fn<Save>> } = {}) {
  const onBack = vi.fn()
  render(<RouteView load={load} save={save} onBack={onBack} />)
  return { load, save, onBack, user: userEvent.setup() }
}

const stop = (name: string) => within(screen.getByRole('listitem', { name }))
/** The leg to a stop, between its card and the one before (FR-54). */
const way = (name: string) => within(screen.getByRole('listitem', { name: `Way to ${name}` }))

describe('RouteView', () => {
  it('shows the route with its dates, totals and remaining budget (FR-54)', async () => {
    setup()

    expect(await screen.findByRole('heading', { name: 'Cultural Istanbul' })).toBeInTheDocument()
    expect(screen.getByText('Sat 26 Dec – Sun 27 Dec · 2 days')).toBeInTheDocument()
    const totals = within(screen.getByRole('region', { name: 'Trip totals' }))
    expect(totals.getByText('At least ₺13,950')).toBeInTheDocument()
    expect(totals.getByText('46 min')).toBeInTheDocument()
    // One fee is unknown, so the remaining budget is an upper bound (FR-35).
    expect(totals.getByText('Budget left')).toBeInTheDocument()
    expect(totals.getByText('At most ₺1,050')).toBeInTheDocument()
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
    expect(
      way('Sultan Ahmed Mosque').getByText('From your accommodation · walk 6 min'),
    ).toBeInTheDocument()
    expect(mosque.getByText('Free')).toBeInTheDocument()
    expect(mosque.getByText(/An Ottoman landmark/)).toBeInTheDocument()

    expect(way('Topkapı Palace').getByText('Walk 8 min')).toBeInTheDocument()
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
      way('Galata Tower').getByText('From your accommodation · by taxi or car 25 min · estimated'),
    ).toBeInTheDocument()
    expect(tower.getByText('This place is currently not available')).toBeInTheDocument()
    expect(screen.queryByRole('listitem', { name: 'Topkapı Palace' })).not.toBeInTheDocument()
  })

  it('saves a draft under a title and shows the saved route from the answer (FR-59)', async () => {
    const draft: StoredRoute = { ...STORED, status: 'draft', title: null, version: 1 }
    const saved: StoredRoute = { ...draft, status: 'saved', title: 'Winter trip', version: 2 }
    const load = vi.fn<Load>().mockResolvedValue({ ok: true, route: draft })
    const { save, user } = setup({
      load,
      save: vi.fn<Save>().mockResolvedValue({ ok: true, route: saved }),
    })

    expect(await screen.findByRole('heading', { name: 'Draft' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Winter trip')
    await user.click(screen.getByRole('button', { name: 'Save route' }))

    expect(save).toHaveBeenCalledExactlyOnceWith(draft, 'Winter trip')
    expect(await screen.findByRole('heading', { name: 'Winter trip' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
    expect(load).toHaveBeenCalledOnce()
  })

  it('names an invalid title at the field', async () => {
    const draft: StoredRoute = { ...STORED, status: 'draft', title: null, version: 1 }
    const { user } = setup({
      load: vi.fn<Load>().mockResolvedValue({ ok: true, route: draft }),
      save: vi.fn<Save>().mockResolvedValue({
        ok: false,
        fieldErrors: { title: 'String should have at most 200 characters' },
      }),
    })
    await user.click(await screen.findByRole('button', { name: 'Save' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'x')
    await user.click(screen.getByRole('button', { name: 'Save route' }))

    expect(await screen.findByText('String should have at most 200 characters')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Title' })).toHaveAttribute('aria-invalid', 'true')
  })

  it('offers Reload when the draft was changed or deleted elsewhere, not a title error (FR-63)', async () => {
    const draft: StoredRoute = { ...STORED, status: 'draft', title: null, version: 1 }
    const savedElsewhere: StoredRoute = {
      ...draft,
      status: 'saved',
      title: 'From the other tab',
      version: 2,
    }
    const changed = 'This route was changed elsewhere. Reload to see the latest version.'
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, route: draft })
      .mockResolvedValueOnce({ ok: true, route: savedElsewhere })
    const { user } = setup({
      load,
      save: vi
        .fn<Save>()
        .mockResolvedValue({ ok: false, fieldErrors: {}, message: changed, conflict: true }),
    })
    await user.click(await screen.findByRole('button', { name: 'Save' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Winter trip')
    await user.click(screen.getByRole('button', { name: 'Save route' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(changed)
    expect(screen.getByRole('textbox', { name: 'Title' })).not.toHaveAttribute(
      'aria-invalid',
      'true',
    )
    await user.click(screen.getByRole('button', { name: 'Reload' }))

    expect(await screen.findByRole('heading', { name: 'From the other tab' })).toBeInTheDocument()
  })

  it('offers Reload for a draft that no longer exists', async () => {
    const draft: StoredRoute = { ...STORED, status: 'draft', title: null, version: 1 }
    const { user } = setup({
      load: vi.fn<Load>().mockResolvedValue({ ok: true, route: draft }),
      save: vi.fn<Save>().mockResolvedValue({
        ok: false,
        fieldErrors: {},
        message: 'Route not found',
        notFound: true,
      }),
    })
    await user.click(await screen.findByRole('button', { name: 'Save' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Winter trip')
    await user.click(screen.getByRole('button', { name: 'Save route' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Route not found')
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument()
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

  it("shows the selected day's map, and replaces it when the day changes (FR-56)", async () => {
    const markers = vi.spyOn(L, 'marker')
    const removed = vi.spyOn(L.Map.prototype, 'remove')
    const { user } = setup()

    expect(await screen.findByRole('region', { name: 'Map of day 1' })).toBeInTheDocument()
    await waitFor(() => expect(markers).toHaveBeenCalledTimes(4))
    markers.mockClear()
    await user.click(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))

    expect(screen.getByRole('region', { name: 'Map of day 2' })).toBeInTheDocument()
    expect(markers.mock.calls.map(([, options]) => options?.title)).toEqual([
      'Hotel in Sultanahmet',
      '1. Galata Tower',
    ])
    expect(removed).toHaveBeenCalledOnce()
  })

  it('keeps the list usable when the map is not available, and on the next day (UC-04 A2)', async () => {
    const tiles = vi.spyOn(L, 'tileLayer')
    const { user } = setup()
    await screen.findByRole('region', { name: 'Map of day 1' })

    // Leaflet is initialized in a passive effect after the region has mounted.
    await waitFor(() => expect(tiles).toHaveBeenCalledOnce())
    act(() => {
      tiles.mock.results[0].value.fire('tileerror')
    })

    expect(screen.getByRole('status')).toHaveTextContent('The map is not available right now.')
    expect(screen.getByRole('listitem', { name: 'Topkapı Palace' })).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))
    expect(screen.getByRole('listitem', { name: 'Galata Tower' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeInTheDocument()
  })

  it('shows the shape of the route while it loads', async () => {
    let answer: (result: Awaited<ReturnType<Load>>) => void = () => {}
    setup({ load: vi.fn<Load>(() => new Promise((resolve) => (answer = resolve))) })

    expect(screen.getByRole('status')).toHaveTextContent('Loading the route…')
    expect(document.querySelector('.skeleton')).toHaveAttribute('aria-hidden', 'true')
    answer({ ok: true, route: STORED })
    await screen.findByRole('region', { name: 'Trip totals' })
    expect(document.querySelector('.skeleton')).toBeNull()
  })

  it('tries again after a failed load', async () => {
    const { user } = setup({
      load: vi
        .fn<Load>()
        .mockResolvedValueOnce({
          ok: false,
          fieldErrors: {},
          message: 'Rotala could not be reached.',
        })
        .mockResolvedValueOnce({ ok: true, route: STORED }),
    })

    await user.click(await screen.findByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('heading', { name: 'Cultural Istanbul' })).toBeInTheDocument()
  })

  it('moves between the day tabs with the arrow keys, and each day has a heading (NFR-20)', async () => {
    const { user } = setup()
    const first = await screen.findByRole('tab', { name: 'Day 1 · Sat 26 Dec' })
    expect(
      screen.getByRole('heading', { level: 2, name: 'Day 1 · Sat 26 Dec' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' })).toHaveAttribute(
      'tabindex',
      '-1',
    )

    await user.click(first)
    await user.keyboard('{ArrowRight}')

    const second = screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' })
    expect(second).toHaveFocus()
    expect(second).toHaveAttribute('aria-selected', 'true')
    expect(
      screen.getByRole('heading', { level: 2, name: 'Day 2 · Sun 27 Dec' }),
    ).toBeInTheDocument()
    await user.keyboard('{ArrowRight}')
    expect(first).toHaveFocus()
    await user.keyboard('{End}')
    expect(second).toHaveFocus()
    await user.keyboard('{Home}')
    expect(first).toHaveAttribute('aria-selected', 'true')
  })

  describe('a route over its budget, with an unknown fee and long days', () => {
    it('shows the total and the overspend as lower bounds (FR-35, validation.feature)', async () => {
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route: STRAINED }) })

      const totals = within(await screen.findByRole('region', { name: 'Trip totals' }))
      expect(totals.getByText('At least ₺8,800')).toBeInTheDocument()
      expect(totals.getByText('Over budget')).toBeInTheDocument()
      expect(totals.getByText('At least ₺200')).toBeInTheDocument()
      expect(totals.getByText('1 h 50 min')).toBeInTheDocument()
      expect(screen.getByText('The planned costs are above your budget')).toBeInTheDocument()
    })

    it.each([
      ['marks an overspend as a problem', STRAINED, ['Over budget']],
      ['marks nothing while the budget holds', STORED, []],
    ])('%s (FR-35, NFR-17)', async (_, route, labels) => {
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route }) })

      const totals = await screen.findByRole('region', { name: 'Trip totals' })
      const marked = [...totals.querySelectorAll('[data-over]')]
      expect(marked.map((stat) => stat.querySelector('.stat-label')?.textContent)).toEqual(labels)
    })

    it('never shows the route as within budget while a fee is unknown (FR-35)', async () => {
      const underBudget = {
        ...STRAINED,
        route: {
          ...STRAINED.route,
          warnings: STRAINED.route.warnings?.map((w) =>
            w.code === 'BUDGET_EXCEEDED' ? { ...w, code: 'BUDGET_INCOMPLETE' } : w,
          ),
        },
        trip: { ...STRAINED.trip, budget_try: '9000.00' },
      }
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route: underBudget }) })

      const totals = within(await screen.findByRole('region', { name: 'Trip totals' }))
      expect(totals.getByText('Budget left')).toBeInTheDocument()
      expect(screen.queryByText('The planned costs are above your budget')).toBeNull()
      expect(screen.getByText(/Some entry fees are unknown/)).toBeVisible()
      expect(totals.getByText('At most ₺200')).toBeInTheDocument()
    })

    it("adds the day's costs exactly (NFR-28)", async () => {
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route: STRAINED }) })

      const day = within(await screen.findByRole('region', { name: 'Day 1 totals' }))
      expect(day.getByText('At least ₺6,594')).toBeInTheDocument()
      expect(day.getByText('1 h 30 min')).toBeInTheDocument()
    })

    it('starts the first leg at the accommodation even after a lunch there (FR-54)', async () => {
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route: STRAINED }) })

      expect(
        (await screen.findByRole('listitem', { name: 'Way to Museum C' })).textContent,
      ).toContain('From your accommodation · by taxi or car 1 h 15 min')
      expect(way('Small Gallery').getByText('Walk 10 min')).toBeInTheDocument()
    })

    it('says a visit is closed at its planned time, on any day, and marks a stop after midnight', async () => {
      const { user } = setup({
        load: vi.fn<Load>().mockResolvedValue({ ok: true, route: STRAINED }),
      })
      await user.click(await screen.findByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))

      expect(
        stop('Pera Museum').getByText('Pera Museum is closed at the planned time'),
      ).toBeInTheDocument()
      expect(stop('Dinner').getByText('23:30–00:30 (+1)')).toBeInTheDocument()
    })

    it('renders accommodation midday break and end-of-day return stops without visit numbers (CR-16)', async () => {
      const withStayStops = structuredClone(STORED)
      withStayStops.route.days[0].stops.push(
        {
          position: 6,
          kind: 'accommodation',
          place_id: null,
          label: 'Accommodation break',
          arrival_minute: 900,
          departure_minute: 960,
          travel_minutes_from_previous: 9,
          travel_mode: 'walking',
          cost_try: '0.00',
          explanation: null,
        },
        {
          position: 7,
          kind: 'accommodation',
          place_id: null,
          label: 'Return to accommodation',
          arrival_minute: 1150,
          departure_minute: 1150,
          travel_minutes_from_previous: 10,
          travel_mode: 'walking',
          cost_try: '0.00',
          explanation: null,
        },
      )
      setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, route: withStayStops }) })

      await screen.findByRole('heading', { name: 'Cultural Istanbul' })
      const stayStops = screen.getAllByRole('listitem', { name: 'Hotel in Sultanahmet' })
      expect(stayStops).toHaveLength(2)
      expect(within(stayStops[0]).getByText('Accommodation break · 15:00–16:00')).toBeInTheDocument()
      expect(within(stayStops[1]).getByText('Return to accommodation · 19:10')).toBeInTheDocument()
    })

    it('labels motorized legs by the transport mode and asks for suggestions in both modes (CR-16, FR-69)', async () => {
      const transitRoute = structuredClone(STRAINED)
      transitRoute.trip.transport_mode = 'transit'
      const loadTransitForTransit = vi.fn().mockResolvedValue({ ok: false })
      render(
        <RouteView
          load={vi.fn<Load>().mockResolvedValue({ ok: true, route: transitRoute })}
          save={vi.fn<Save>().mockResolvedValue({ ok: true, route: transitRoute })}
          onBack={vi.fn()}
          loadTransit={loadTransitForTransit}
        />,
      )

      expect(
        (await screen.findByRole('listitem', { name: 'Way to Museum C' })).textContent,
      ).toContain('From your accommodation · by public transport 1 h 15 min')
      expect(loadTransitForTransit).toHaveBeenCalledTimes(1)

      const drivingRoute = structuredClone(STRAINED)
      drivingRoute.trip.transport_mode = 'driving'
      const loadTransitForDriving = vi.fn().mockResolvedValue({ ok: false })
      render(
        <RouteView
          load={vi.fn<Load>().mockResolvedValue({ ok: true, route: drivingRoute })}
          save={vi.fn<Save>().mockResolvedValue({ ok: true, route: drivingRoute })}
          onBack={vi.fn()}
          loadTransit={loadTransitForDriving}
        />,
      )
      // SC-11: a trip by car gets the suggestions too, as information only.
      await waitFor(() => expect(loadTransitForDriving).toHaveBeenCalledTimes(1))
      const [, byCar] = screen.getAllByRole('listitem', { name: 'Way to Museum C' })
      expect(byCar.textContent).toContain('From your accommodation · by taxi or car 1 h 15 min')
    })

    it('labels the map legs of a public transport route as the list does (CR-16)', async () => {
      const tips = vi.spyOn(L.Layer.prototype, 'bindTooltip')
      const transitRoute = structuredClone(STRAINED)
      transitRoute.trip.transport_mode = 'transit'
      render(
        <RouteView
          load={vi.fn<Load>().mockResolvedValue({ ok: true, route: transitRoute })}
          save={vi.fn<Save>().mockResolvedValue({ ok: true, route: transitRoute })}
          onBack={vi.fn()}
          loadTransit={vi.fn().mockResolvedValue({ ok: false })}
        />,
      )
      await screen.findByRole('listitem', { name: 'Way to Museum C' })
      await waitFor(() => expect(tips).toHaveBeenCalled())
      const labels = tips.mock.calls.map(([content]) => (content as HTMLElement).textContent ?? '')
      expect(labels).toContain('From your accommodation · by public transport 1 h 15 min')
      expect(labels.some((label) => label.includes('taxi or car'))).toBe(false)
    })

    it('shows active trip preferences (transport, day hours, walking limit, meal times) and updates per day (CR-16)', async () => {
      const customRoute = structuredClone(STORED)
      customRoute.trip.transport_mode = 'transit'
      customRoute.preferences = {
        max_walking_minutes: 10,
        category_weights: { park: 2, museum: 0 },
        transit_modes: ['SUBWAY', 'FERRY'],
        day_start_minute: 600,
        day_end_minute: 1260,
        day_hours_overrides: { '1': { start_minute: 690, end_minute: null } },
        lunch_minute: 780,
        dinner_minute: null,
        meal_minutes: 45,
        meal_times_overrides: {},
      }
      const { user } = setup({
        load: vi.fn<Load>().mockResolvedValue({ ok: true, route: customRoute }),
      })

      const prefs = within(await screen.findByRole('list', { name: 'Active trip preferences' }))
      expect(prefs.getByText('Metro, Ferry')).toBeInTheDocument()
      expect(prefs.getByText('11:30–21:00')).toBeInTheDocument()
      expect(prefs.getByText('Hotel in Sultanahmet')).toBeInTheDocument()
      // The row scrolls sideways on a phone, but a very long name still ends with dots there; its
      // title has the whole name (NFR-19).
      expect(prefs.getByTitle('Hotel in Sultanahmet')).toBeInTheDocument()
      expect(prefs.getByText('More parks')).toBeInTheDocument()
      expect(prefs.getByText('No museums')).toBeInTheDocument()
      expect(prefs.getByText('Walk ≤ 10 min')).toBeInTheDocument()
      expect(prefs.getByText('Lunch ~13:00 · Meals 45 min')).toBeInTheDocument()

      // Switching to Day 2 falls back from Day 1's 11:30 override to the global 10:00–21:00 hours.
      await user.click(screen.getByRole('tab', { name: 'Day 2 · Sun 27 Dec' }))
      expect(prefs.getByText('10:00–21:00')).toBeInTheDocument()
    })
  })
})
