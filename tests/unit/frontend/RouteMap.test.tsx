/**
 * The day's map (WBS-8.2). Tests FR-56, FR-57 and NFR-29; UC-04 A2; route_view.feature
 * (@SC-01, "The map shows numbered visits, the hotel and the OpenStreetMap credit").
 */
import { act, render, screen } from '@testing-library/react'
import L from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { dayPoints } from '@/routes/mapPoints'
import { RouteMap } from '@/routes/RouteMap'

import { STORED } from './storedRoute'

afterEach(() => vi.restoreAllMocks())

describe('dayPoints', () => {
  it("numbers the day's visits in visit order and leaves out the meal breaks (FR-56)", () => {
    const points = dayPoints(STORED, 1)

    expect(points.visits.map((v) => [v.number, v.name])).toEqual([
      [1, 'Sultan Ahmed Mosque'],
      [2, 'Topkapı Palace'],
      [3, 'İstanbul Arkeoloji Müzeleri'],
    ])
  })

  it('has a separate accommodation and a line that starts there and follows the visits', () => {
    const points = dayPoints(STORED, 1)

    expect(points.accommodation).toEqual({ name: 'Hotel in Sultanahmet', lat: 41.006, lon: 28.976 })
    expect(points.line).toEqual([[41.006, 28.976], ...points.visits.map((v) => [v.lat, v.lon])])
  })

  it('starts the line at the first visit when there is no accommodation', () => {
    const points = dayPoints({ ...STORED, trip: { ...STORED.trip, accommodation: null } }, 1)

    expect(points.accommodation).toBeNull()
    expect(points.line).toHaveLength(3)
  })
})

describe('RouteMap', () => {
  it('shows the OpenStreetMap credit, linked to its copyright page (FR-57)', () => {
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    const credit = screen.getByRole('link', { name: 'OpenStreetMap' })
    expect(credit).toHaveAttribute('href', 'https://www.openstreetmap.org/copyright')
    expect(credit.closest('p')).toHaveTextContent('© OpenStreetMap contributors')
    expect(screen.getByRole('region', { name: 'Map of day 1' })).toBeInTheDocument()
  })

  it('draws a numbered marker per visit, one for the accommodation, and the line (FR-56)', () => {
    const markers = vi.spyOn(L, 'marker')
    const lines = vi.spyOn(L, 'polyline')

    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    const titles = markers.mock.calls.map(([, options]) => options?.title)
    expect(titles).toEqual([
      'Hotel in Sultanahmet',
      '1. Sultan Ahmed Mosque',
      '2. Topkapı Palace',
      '3. İstanbul Arkeoloji Müzeleri',
    ])
    expect(lines).toHaveBeenCalledOnce()
  })

  it('loads tiles from the configured address (NFR-29)', () => {
    const tiles = vi.spyOn(L, 'tileLayer')

    render(
      <RouteMap
        points={dayPoints(STORED, 1)}
        label="Map of day 1"
        tileUrl="https://tiles.example/{z}/{x}/{y}.png"
      />,
    )

    expect(tiles.mock.calls[0][0]).toBe('https://tiles.example/{z}/{x}/{y}.png')
  })

  it('says when the map cannot be loaded, and the list stays usable (UC-04 A2)', () => {
    const tiles = vi.spyOn(L, 'tileLayer')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    act(() => {
      tiles.mock.results[0].value.fire('tileerror')
    })

    expect(screen.getByRole('status')).toHaveTextContent('The map is not available right now.')
  })
})
