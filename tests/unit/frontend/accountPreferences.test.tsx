/** The saved trip preferences: UI-08 and the trip form that starts with them (CR-19). */
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { PreferencesForm } from '@/account/PreferencesForm'
import { logOutEverywhere, saveSession } from '@/auth/session'
import { TripForm, type TripDefaults } from '@/trip/TripForm'

import { fakeToken } from './fakeToken'

const NONE: TripDefaults = { pace: null, budget_level: null, transport_mode: null, interests: [] }
const MINE: TripDefaults = {
  pace: 'relaxed',
  budget_level: 'mid_range',
  transport_mode: 'transit',
  interests: ['museum', 'park'],
}
const PATH = '/api/v1/account/preferences'
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })

let stored: Record<string, TripDefaults>
let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

beforeEach(() => {
  stored = {}
  fetchMock = vi.fn<typeof fetch>(async (url, init) => {
    if (url !== PATH) return json(500, { detail: 'Unexpected' })
    const token = new Headers(init?.headers).get('Authorization')!
    if (init?.method === 'PUT') stored[token] = JSON.parse(String(init.body))
    return json(200, stored[token] ?? NONE)
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('scrollTo', vi.fn())
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('PreferencesForm', () => {
  it('saves the choices and tells the app', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    render(<PreferencesForm onSaved={onSaved} />)

    await user.selectOptions(await screen.findByLabelText('Pace'), 'Relaxed')
    await user.click(screen.getByLabelText('Parks'))
    await user.click(screen.getByLabelText('Museums'))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByRole('status')).toHaveTextContent('have been saved')
    expect(onSaved).toHaveBeenCalledExactlyOnceWith({
      ...NONE,
      pace: 'relaxed',
      interests: ['museum', 'park'],
    })
  })

  it('takes a choice back and keeps the choices when saving fails', async () => {
    stored[`Bearer ${fakeToken('elena-id')}`] = MINE
    const user = userEvent.setup()
    const onSaved = vi.fn()
    render(<PreferencesForm onSaved={onSaved} />)
    const pace = await screen.findByLabelText('Pace')
    expect(pace).toHaveValue('relaxed')
    fetchMock.mockResolvedValue(json(500, { detail: 'Internal Server Error' }))

    await user.selectOptions(pace, 'No preference')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(pace).toHaveValue('')
    expect(onSaved).not.toHaveBeenCalled()
  })
})

describe('TripForm with preferences', () => {
  const chosen = (name: string) => screen.getByRole('radio', { name })

  it('starts with them, also when they arrive after the form', () => {
    const { rerender } = render(<TripForm onSubmit={vi.fn()} />)
    expect(chosen('Relaxed')).not.toBeChecked()

    rerender(<TripForm onSubmit={vi.fn()} defaults={MINE} />)

    expect(chosen('Relaxed')).toBeChecked()
    expect(chosen('Mid-range')).toBeChecked()
    expect(screen.getByLabelText('Museums')).toBeChecked()
    expect(screen.getByLabelText('Parks')).toBeChecked()
  })

  it('never replaces what the traveler chose in the form', async () => {
    const user = userEvent.setup()
    const { rerender } = render(<TripForm onSubmit={vi.fn()} />)
    await user.click(chosen('Intensive'))
    await user.click(screen.getByLabelText('Markets'))
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')

    rerender(<TripForm onSubmit={vi.fn()} defaults={MINE} />)

    expect(chosen('Intensive')).toBeChecked()
    expect(screen.getByLabelText('Markets')).toBeChecked()
    expect(screen.getByLabelText('Museums')).not.toBeChecked()
    expect(chosen('Mid-range')).toBeChecked()
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
  })
})

describe('the app', () => {
  it("fills each account's form with its own preferences only (NFR-15)", async () => {
    stored[`Bearer ${fakeToken('elena-id')}`] = MINE
    render(<App />)
    await waitFor(() => expect(screen.getByLabelText('Museums')).toBeChecked())

    act(() => {
      logOutEverywhere()
      saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
    })

    expect(screen.getByLabelText('Museums')).not.toBeChecked()
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(screen.getByLabelText('Museums')).not.toBeChecked()
  })
})
