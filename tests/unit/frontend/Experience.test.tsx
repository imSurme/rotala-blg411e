/** Traveler flow regressions. SC-01, SC-03, SC-04, SC-05, NFR-19, NFR-20. */
import { render, screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import App from '@/App'
import { TripForm } from '@/trip/TripForm'
import { RouteView } from '@/routes/RouteView'
import { saveSession } from '@/auth/session'
import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})
const draft = { ...STORED, title: null, status: 'draft' as const }
const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status })
function setup() {
  const fetcher = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetcher)
  saveSession(fakeToken('owner'), 3600, 'test@example.invalid')
  const save = vi.fn().mockResolvedValue({ ok: true, route: { ...STORED, version: 5 } })
  render(<RouteView load={async () => ({ ok: true, route: draft })} save={save} onBack={vi.fn()} />)
  return { user: userEvent.setup(), fetcher }
}
it('switches account tabs with arrows and Home (NFR-20)', async () => {
  const user = userEvent.setup()
  render(<App />)
  screen.getByRole('tab', { name: 'Log in' }).focus()
  await user.keyboard('{ArrowRight}')
  expect(screen.getByRole('tab', { name: 'Register' })).toHaveFocus()
  await user.keyboard('{Home}')
  expect(screen.getByRole('tab', { name: 'Log in' })).toHaveFocus()
})
it('keeps the trip on Home and focuses a refused date (FR-19, FR-20)', async () => {
  const user = userEvent.setup()
  saveSession(fakeToken('owner'), 3600, 'test@example.invalid')
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        response({ detail: [{ loc: ['body', 'start_date'], msg: 'Pick a date' }] }, 422),
      ),
  )
  render(<App />)
  await user.type(screen.getByLabelText('Budget (TL)'), '2800')
  await user.click(screen.getByRole('button', { name: 'Account' }))
  await user.click(screen.getByLabelText('Rotala home'))
  expect(screen.getByLabelText('Budget (TL)')).toBeVisible()
  expect(screen.getByLabelText('Budget (TL)')).toHaveValue('2800')
  await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
  await screen.findByText('Pick a date')
  expect(screen.getByLabelText('Start date')).toHaveFocus()
})
it('picks the map center from the keyboard, keeps a refused point and clears it (FR-18)', async () => {
  const user = userEvent.setup()
  const send = vi
    .fn()
    .mockResolvedValue({ ok: false, fieldErrors: { accommodation: 'Outside Istanbul' } })
  render(<TripForm onSubmit={send} />)
  await user.click(screen.getByRole('button', { name: 'Choose on map' }))
  const use = await screen.findByRole('button', { name: 'Use map center' })
  use.focus()
  await user.keyboard('{Enter}')
  await user.type(screen.getByLabelText('Accommodation name'), 'Hotel')
  await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
  expect(send.mock.calls[0][0].accommodation).toEqual({
    lat: expect.any(Number),
    lon: expect.any(Number),
    name: 'Hotel',
  })
  expect(await screen.findByText('Outside Istanbul')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Remove accommodation' }))
  await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
  expect(send.mock.calls[1][0].accommodation).toBeUndefined()
})
it('shows server totals and keeps day 2 through Cancel and Save (FR-54, FR-59)', async () => {
  const { user } = setup()
  const totals = within(await screen.findByRole('region', { name: 'Trip totals' }))
  expect(totals.getByText('₺1,000')).toBeVisible()
  const day = within(screen.getByRole('region', { name: 'Day 1 totals' }))
  expect(day.getByText('At least ₺4,900')).toBeVisible()
  expect(day.getByText('₺500')).toBeVisible()
  await user.click(screen.getByRole('tab', { name: /Day 2/ }))
  expect(screen.getByRole('button', { name: 'Remove Galata Tower' })).toBeDisabled()
  await user.click(screen.getByRole('button', { name: 'Save' }))
  await user.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.getByRole('button', { name: 'Save' })).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Save' }))
  await user.type(screen.getByLabelText('Title'), 'Cultural Istanbul')
  await user.click(screen.getByRole('button', { name: 'Save route' }))
  await screen.findByRole('heading', { name: 'Cultural Istanbul' })
  expect(screen.getByRole('tab', { name: /Day 2/ })).toHaveAttribute('aria-selected', 'true')
})
it('loads visit facts and filters unsafe URLs (FR-55)', async () => {
  const { user, fetcher } = setup()
  fetcher.mockResolvedValueOnce(
    response({
      place_id: 11,
      day_number: 1,
      position: 1,
      date: '2026-12-26',
      arrival_minute: 546,
      departure_minute: 591,
      planned_cost_try: '0',
      website: 'javascript:void(0)',
      address: 'Example square',
      hours: {
        status: 'verified',
        visit_status: 'open',
        intervals: [{ opens_minute: 540, closes_minute: 1080, last_entry_minute: 1020 }],
      },
      current_fee: { amount_try: '150', synthetic: true, source_url: 'https://example.org/fees' },
    }),
  )
  await user.click(await screen.findByRole('button', { name: 'Details for Sultan Ahmed Mosque' }))
  const panel = within(await screen.findByRole('dialog'))
  expect(await panel.findByText('Example square')).toBeVisible()
  expect(panel.getByText(/09:00–18:00/)).toBeVisible()
  expect(panel.getByText(/₺150/)).toBeVisible()
  expect(panel.getByText(/synthetic/i)).toBeVisible()
  expect(document.querySelector('a[href^="javascript:"]')).toBeNull()
  expect(fetcher.mock.calls[0][0]).toBe('/api/v1/routes/' + STORED.id + '/places/11')
})
it('shows a pending operation, then the actual changed positions on confirmation (FR-51–53)', async () => {
  const { user, fetcher } = setup()
  let confirm!: (answer: Response) => void
  fetcher.mockReturnValueOnce(new Promise<Response>((resolve) => { confirm = resolve }))
  await user.click(await screen.findByRole('button', { name: 'Move Sultan Ahmed Mosque down' }))
  expect(screen.getByRole('status')).toHaveTextContent('Moving visit')
  expect(screen.getAllByRole('listitem', { name: /Sultan|Topkapı/ })[0]).toHaveAccessibleName('Sultan Ahmed Mosque')
  expect(screen.queryByText('Updated')).toBeNull()
  const next = structuredClone(draft)
  next.version++
  const stops = next.route.days[0].stops
  const [a, b] = stops
  stops.splice(0, 2, { ...b, position: 1 }, { ...a, position: 2 })
  confirm(response(next))
  expect(await screen.findByText('Stop 1 → 2')).toBeVisible()
  expect(screen.getByText('Stop 2 → 1')).toBeVisible()
  expect(screen.queryByText(/Moving visit/)).toBeNull()
  expect(screen.getAllByRole('listitem', { name: /Sultan|Topkapı/ })[0]).toHaveAccessibleName('Topkapı Palace')
})
it('moves a visit with its current version, then handles a conflict on removal (FR-50–53, FR-63)', async () => {
  const { user, fetcher } = setup()
  fetcher
    .mockResolvedValueOnce(
      response({
        ...draft,
        version: 5,
        route: { ...draft.route, warnings: [{ code: 'DAY_WINDOW_EXCEEDED', day: 1, position: 1 }] },
      }),
    )
    .mockResolvedValueOnce(response({ detail: 'Changed elsewhere' }, 409))
  const down = await screen.findByRole('button', { name: 'Move Sultan Ahmed Mosque down' })
  expect(screen.getByRole('button', { name: 'Move Sultan Ahmed Mosque up' })).toBeDisabled()
  await user.click(down)
  await screen.findByText(/From here the day/)
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({
    version: 4,
    direction: 'down',
  })
  await user.click(screen.getByRole('button', { name: 'Remove Topkapı Palace' }))
  expect(await screen.findByText('Changed elsewhere')).toBeVisible()
  expect(fetcher.mock.calls[1][0]).toMatch(/visits\/12\?version=5$/)
  expect(screen.getByRole('button', { name: 'Reload' })).toBeEnabled()
})
it('filters existing places and adds to the chosen day (FR-52)', async () => {
  const { user, fetcher } = setup()
  fetcher
    .mockResolvedValueOnce(
      response({
        places: [
          { id: 11, name: 'Already here', district: 'Fatih', category_code: 'museum' },
          {
            id: 19,
            name: 'Süleymaniye Camii',
            district: 'Fatih',
            category_code: 'place_of_worship',
          },
        ],
      }),
    )
    .mockResolvedValueOnce(response({ ...draft, version: 5 }))
  await user.click(await screen.findByRole('button', { name: 'Add a place' }))
  await user.type(screen.getByLabelText('Place name'), 'suleymaniye')
  await user.click(screen.getByRole('button', { name: 'Search' }))
  expect(screen.queryByText('Already here')).toBeNull()
  await user.selectOptions(screen.getByLabelText('Add to day'), '2')
  await user.click(await screen.findByRole('button', { name: 'Add Süleymaniye Camii' }))
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2))
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toEqual({
    version: 4,
    place_id: 19,
    day: 2,
  })
})

it('marks changed visits and highlights the changed day after a text edit (FR-48)', async () => {
  const user = userEvent.setup()
  const updated = structuredClone(draft)
  updated.version++
  updated.route.days[1].stops[0].arrival_minute += 15
  render(
    <RouteView
      load={async () => ({ ok: true, route: draft })}
      save={vi.fn()}
      onBack={vi.fn()}
      editText={async () => ({ kind: 'applied', route: updated, summary: 'Day 2 updated.' })}
    />,
  )
  await user.click(await screen.findByLabelText('Describe a change'))
  await user.click(await screen.findByRole('button', { name: 'Reduce walking' }))
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  expect(await screen.findByText('Day 2 updated.')).toBeVisible()
  expect(screen.getByText('09:20 → 09:35')).toBeVisible()
  expect(screen.getByRole('tab', { name: /Day 2/ })).toHaveAttribute('aria-selected', 'true')
  await waitFor(() => expect(document.querySelector('.map-pin.is-updated')).toBeTruthy())
  expect(
    within(screen.getByRole('listitem', { name: 'Galata Tower' })).getByText('Updated'),
  ).toBeVisible()
})

it('shows the disconnected text editor without sending a request (#144, FR-44)', async () => {
  const { user, fetcher } = setup()
  const bar = await screen.findByRole('form', { name: 'Rotala AI' })
  expect(bar.closest('#day-panel')).toBeNull()
  await user.click(within(bar).getByRole('textbox'))
  expect(screen.getByText(/Text editing is not connected yet/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Apply change' })).toBeDisabled()
  expect(fetcher).not.toHaveBeenCalled()
})

it('keeps the current visits on a refused removal and offers reload on 404 (FR-50, FR-63)', async () => {
  const { user, fetcher } = setup()
  fetcher
    .mockResolvedValueOnce(response({ detail: [{ msg: 'Add another visit first.' }] }, 422))
    .mockResolvedValueOnce(response({ detail: 'Route not found' }, 404))
  const remove = await screen.findByRole('button', { name: 'Remove Topkapı Palace' })
  await user.click(remove)
  expect(await screen.findByText('Add another visit first.')).toBeVisible()
  expect(remove).toBeEnabled()
  await user.click(remove)
  expect(await screen.findByText('Route not found')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Reload' })).toBeEnabled()
  expect(remove).toBeVisible()
})
