/** Visits marked as visited, in the list and on the map (FR-81, CR-21). */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { StoredRoute } from '@/api/savedRoutes'
import { logOutEverywhere, saveSession } from '@/auth/session'
import { LanguageSwitch } from '@/components/layout/LanguageSwitch'
import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'

import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) }))

const PALACE = 12
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })
const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  chooseLanguage('en')
  logOutEverywhere()
  vi.unstubAllGlobals()
  localStorage.clear()
})

async function open(visited?: number[]) {
  const route: StoredRoute = { ...STORED, visited_place_ids: visited }
  render(
    <>
      <LanguageSwitch />
      <RouteView
        load={async () => ({ ok: true, route })}
        save={async () => ({ ok: true, route })}
        onBack={() => {}}
      />
    </>,
  )
  await screen.findByRole('heading', { level: 1, name: STORED.title! })
  // The map is loaded after the page, so its pins come later.
  await screen.findByRole('button', { name: /Select Topkapı Palace/ })
  return userEvent.setup()
}
const row = (name = 'Topkapı Palace') => screen.getByRole('listitem', { name })
const button = (name = 'Topkapı Palace') =>
  within(row(name)).getByRole('button', { name: `Visited: ${name}` })
const pin = (name: string) => screen.getByRole('button', { name: new RegExp(`Select ${name}`) })

describe('a visit marked as visited', () => {
  it('is sent to the API, shown on its row and its pin, and can be taken back', async () => {
    const user = await open()
    expect(button()).toHaveAttribute('aria-pressed', 'false')

    fetchMock.mockResolvedValueOnce(json(200, { place_ids: [PALACE] }))
    await user.click(button())

    await waitFor(() => expect(button()).toHaveAttribute('aria-pressed', 'true'))
    expect(row()).toHaveAttribute('data-visited', 'true')
    expect(button('Sultan Ahmed Mosque')).toHaveAttribute('aria-pressed', 'false')
    expect(pin('Topkapı Palace').querySelector('.map-pin')).toHaveClass('is-visited')
    expect(pin('Topkapı Palace')).toHaveAccessibleName(/visited/)
    expect(pin('Sultan Ahmed Mosque').querySelector('.map-pin')).not.toHaveClass('is-visited')

    fetchMock.mockResolvedValueOnce(json(200, { place_ids: [] }))
    await user.click(button())

    await waitFor(() => expect(button()).toHaveAttribute('aria-pressed', 'false'))
    expect(pin('Topkapı Palace').querySelector('.map-pin')).not.toHaveClass('is-visited')
    const url = `/api/v1/routes/${STORED.id}/visited/${PALACE}`
    expect(fetchMock.mock.calls.map(([to, init]) => `${init?.method} ${to}`)).toEqual([
      `PUT ${url}`,
      `DELETE ${url}`,
    ])
  })

  it('is shown when the route is opened, also in Turkish', async () => {
    const user = await open([PALACE])
    expect(button()).toHaveAttribute('aria-pressed', 'true')
    expect(pin('Topkapı Palace').querySelector('.map-pin')).toHaveClass('is-visited')

    await user.click(screen.getByRole('button', { name: /Türkçe|TR/ }))

    expect(screen.getByRole('button', { name: 'Gezildi: Topkapı Sarayı' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(document.querySelectorAll('.map-pin.is-visited')).toHaveLength(1)
  })

  it('stays as it was and says why when the API refuses', async () => {
    const user = await open()
    fetchMock.mockResolvedValueOnce(json(404, { detail: 'Route not found' }))

    await user.click(button())

    expect(await screen.findByRole('alert')).toHaveTextContent('Route not found')
    expect(button()).toHaveAttribute('aria-pressed', 'false')
  })

  it('sends one request while the answer is on its way', async () => {
    const user = await open()
    let answer = (_: Response) => {}
    fetchMock.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))

    await user.click(button())
    await user.click(button())
    answer(json(200, { place_ids: [PALACE] }))

    await waitFor(() => expect(button()).toHaveAttribute('aria-pressed', 'true'))
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('is not offered for a meal', async () => {
    await open()
    expect(within(row('Lunch')).queryByRole('button', { name: /Visited/ })).toBeNull()
  })
})
