/** The map of the saved routes' places on the account page, UI-08 (CR-19). */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import L from 'leaflet'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { SavedPlaces } from '@/account/SavedPlaces'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'
import { MAP_LIMITS } from '@/routes/mapPoints'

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
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('draws every place, counts the districts and lists the places by district', async () => {
  fetchMock.mockResolvedValue(json(200, { places: PLACES, district_count: 2 }))
  render(<SavedPlaces />)

  expect(await screen.findByText('2 districts, 2 places')).toBeInTheDocument()
  const map = await screen.findByRole('region', { name: /^Map of the places/ })
  // The map is made in an effect, a moment after its frame is on the page.
  await waitFor(() => expect(map.querySelectorAll('path.leaflet-interactive')).toHaveLength(2))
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

it('ends at the region and at a building, and zooms with the wheel only while it has the focus', async () => {
  const maps = vi.spyOn(L, 'map')
  fetchMock.mockResolvedValue(json(200, { places: PLACES, district_count: 2 }))
  render(<SavedPlaces />)
  await screen.findByRole('region', { name: /^Map of the places/ })
  await waitFor(() => expect(maps).toHaveReturned())
  const map = maps.mock.results[0].value as L.Map

  expect([map.getMinZoom(), map.getMaxZoom()]).toEqual([MAP_LIMITS.minZoom, MAP_LIMITS.maxZoom])
  expect(map.options.maxBounds).toEqual(L.latLngBounds(MAP_LIMITS.maxBounds as L.LatLngTuple[]))
  expect(map.options.maxBoundsViscosity).toBe(1)
  // Before a click on the map, the page scrolls past it.
  expect(map.scrollWheelZoom.enabled()).toBe(false)
  act(() => map.getContainer().focus())
  expect(map.scrollWheelZoom.enabled()).toBe(true)
  act(() => map.getContainer().blur())
  expect(map.scrollWheelZoom.enabled()).toBe(false)
})
