/** The map of the saved routes' places on the account page, UI-08 (CR-19). */
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { SavedPlaces } from '@/account/SavedPlaces'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'

import { fakeToken } from './fakeToken'

const PLACES = [
  {
    place_id: 1,
    name: 'Sultanahmet Camii',
    name_en: 'Blue Mosque',
    district: 'Fatih',
    lat: 41.0054,
    lon: 28.9768,
  },
  {
    place_id: 2,
    name: '<b>Çarşı</b>',
    name_en: null,
    district: 'Kadıköy',
    lat: 40.9901,
    lon: 29.025,
  },
]
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('draws every place, counts the districts and lists the places by district', async () => {
  fetchMock.mockResolvedValue(json(200, { places: PLACES, district_count: 2 }))
  render(<SavedPlaces />)

  expect(await screen.findByText('2 districts, 2 places')).toBeInTheDocument()
  const map = await screen.findByRole('region', { name: /^Map of the places/ })
  expect(map.querySelectorAll('path.leaflet-interactive')).toHaveLength(2)
  expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeInTheDocument()

  await userEvent.setup().click(screen.getByText('Show as a list'))
  const fatih = screen.getByRole('heading', { name: 'Fatih' }).parentElement!
  expect(within(fatih).getByText('Blue Mosque')).toBeInTheDocument()
  // A name is text, never HTML.
  expect(screen.getByText('<b>Çarşı</b>')).toBeInTheDocument()
})

it('explains what will be here while no route is saved, without a map', async () => {
  fetchMock.mockResolvedValue(json(200, { places: [], district_count: 0 }))
  render(<SavedPlaces />)

  expect(await screen.findByText(/^The places of the routes you save/)).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: /^Map/ })).not.toBeInTheDocument()
})

it('names the places in Turkish', async () => {
  fetchMock.mockResolvedValue(json(200, { places: PLACES, district_count: 2 }))
  act(() => chooseLanguage('tr'))
  render(<SavedPlaces />)

  expect(await screen.findByText('2 ilçe, 2 yer')).toBeInTheDocument()
  expect(screen.getByText('Sultanahmet Camii')).toBeInTheDocument()
})
