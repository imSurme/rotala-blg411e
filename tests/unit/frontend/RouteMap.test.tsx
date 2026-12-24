/**
 * The day's map (WBS-8.2). Tests FR-56, FR-57 and NFR-29; UC-04 A2; route_view.feature
 * (@SC-01, "The map shows numbered visits, the hotel and the OpenStreetMap credit").
 */
import { act, render, screen } from '@testing-library/react'
import L from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { OSM_TILES, dayPoints, tileUrlFrom } from '@/routes/mapPoints'
import { routeChanges } from '@/routes/routeChanges'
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

  it('routes the polyline through midday and end-of-day accommodation stops without numbering them (CR-16)', () => {
    const withReturn = structuredClone(STORED)
    withReturn.route.days[0].stops.push({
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

    const points = dayPoints(withReturn, 1)

    expect(points.visits).toHaveLength(3)
    expect(points.line[0]).toEqual([41.006, 28.976])
    expect(points.line[points.line.length - 1]).toEqual([41.006, 28.976])
    expect(points.line).toHaveLength(5)
    expect(routeChanges(STORED, withReturn)).toMatchObject({ firstDay: 1, firstLeg: -6 })
  })
})

describe('RouteMap', () => {
  it('preserves map tiles, zoom and pins on a timing edit, and redraws the line on reorder (FR-48, FR-56)', () => {
    const maps = vi.spyOn(L, 'map')
    const tiles = vi.spyOn(L, 'tileLayer')
    const lines = vi.spyOn(L, 'polyline')
    const first = dayPoints(STORED, 1)
    const { rerender } = render(<RouteMap points={first} label="Day 1" />)
    const marker = document.querySelector('.map-pin:not(.map-pin-home)')
    const fit = vi.spyOn(maps.mock.results[0].value, 'fitBounds')
    rerender(<RouteMap points={structuredClone(first)} label="Day 1" />)
    expect(document.querySelector('.map-pin:not(.map-pin-home)')).toBe(marker)
    expect(lines).toHaveBeenCalledOnce()
    const next = structuredClone(STORED)
    const stops = next.route.days[0].stops
    const start = stops.shift()!
    stops.splice(1, 0, start)
    const moved = dayPoints(next, 1)
    rerender(<RouteMap points={moved} label="Day 1" />)
    expect(lines).toHaveBeenLastCalledWith(moved.line, expect.anything())
    expect(maps).toHaveBeenCalledOnce()
    expect(tiles).toHaveBeenCalledOnce()
    expect(fit).not.toHaveBeenCalled()
  })

  it('shows the OpenStreetMap credit, linked to its copyright page (FR-57)', () => {
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    const credit = screen.getByRole('link', { name: 'OpenStreetMap' })
    expect(credit).toHaveAttribute('href', 'https://www.openstreetmap.org/copyright')
    expect(credit.closest('p')).toHaveTextContent('© OpenStreetMap contributors')
    expect(screen.getByRole('region', { name: 'Map of day 1' })).toBeInTheDocument()
  })

  it('draws a numbered marker per visit, one for the accommodation, and the line in visit order (FR-56)', () => {
    const markers = vi.spyOn(L, 'marker')
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)

    render(<RouteMap points={points} label="Map of day 1" />)

    const drawn = markers.mock.calls.map(([position, options]) => ({
      position,
      title: options?.title,
      pin: (options?.icon?.options as L.DivIconOptions).html,
    }))
    expect(drawn).toEqual([
      {
        position: [41.006, 28.976],
        title: 'Hotel in Sultanahmet',
        pin: '<span class="map-pin map-pin-home">H</span>',
      },
      ...points.visits.map((visit) => ({
        position: [visit.lat, visit.lon],
        title: `${visit.number}. ${visit.name}`,
        pin: `<span class="map-pin">${visit.number}</span>`,
      })),
    ])
    expect(lines).toHaveBeenCalledOnce()
    expect(lines.mock.calls[0][0]).toEqual([
      [41.006, 28.976],
      ...points.visits.map((visit) => [visit.lat, visit.lon]),
    ])
    // Distinct places, so a reversed or shortened line would differ.
    expect(new Set(points.visits.map((visit) => visit.lat)).size).toBe(points.visits.length)
  })

  it('keeps the markers out of the tab order, since activating one does nothing (NFR-20)', () => {
    const markers = vi.spyOn(L, 'marker')

    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    expect(markers.mock.calls.map(([, options]) => options?.keyboard)).toEqual([
      false,
      false,
      false,
      false,
    ])
  })

  it('zooms with the mouse wheel (FR-56)', () => {
    const maps = vi.spyOn(L, 'map')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    expect((maps.mock.results[0].value as L.Map).scrollWheelZoom.enabled()).toBe(true)
  })

  it('credits OpenMapTiles too, whose licence asks for it (FR-57, NFR-29)', () => {
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    expect(screen.getByRole('link', { name: 'OpenMapTiles' })).toHaveAttribute(
      'href',
      'https://openmaptiles.org/',
    )
  })

  it('loads tiles from the configured address, OpenStreetMap without WebGL (NFR-29)', () => {
    const tiles = vi.spyOn(L, 'tileLayer')

    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    render(
      <RouteMap
        points={dayPoints(STORED, 1)}
        label="Map of day 2"
        tileUrl="https://tiles.example/{z}/{x}/{y}.png"
      />,
    )

    expect(tiles.mock.calls.map(([url]) => url)).toEqual([
      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      'https://tiles.example/{z}/{x}/{y}.png',
    ])
  })

  it('takes the tile address from the setting, ignoring an empty or blank value', () => {
    expect(OSM_TILES).toBe('https://tile.openstreetmap.org/{z}/{x}/{y}.png')
    expect(tileUrlFrom(undefined)).toBeUndefined()
    expect(tileUrlFrom('   ')).toBeUndefined()
    expect(tileUrlFrom(' https://tiles.example/{z}/{x}/{y}.png ')).toBe(
      'https://tiles.example/{z}/{x}/{y}.png',
    )
  })

  it('says when no tile can be loaded, and keeps the OpenStreetMap credit (UC-04 A2, FR-57)', () => {
    const tiles = vi.spyOn(L, 'tileLayer')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    act(() => {
      tiles.mock.results[0].value.fire('tileerror')
    })

    expect(screen.getByRole('status')).toHaveTextContent('The map is not available right now.')
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeInTheDocument()
  })

  it('keeps a partly loaded map: one lost tile hides nothing, and a loaded tile clears the notice', () => {
    const tiles = vi.spyOn(L, 'tileLayer')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    const layer = tiles.mock.results[0].value

    act(() => {
      layer.fire('tileerror')
    })
    expect(screen.getByRole('status')).toBeInTheDocument()
    act(() => {
      layer.fire('tileload')
      layer.fire('tileerror')
    })

    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('keeps a map that cannot be set up inside the map, e.g. with a wrong tile address (UC-04 A2)', () => {
    vi.spyOn(L, 'tileLayer').mockImplementation(() => {
      throw new Error('No value provided for variable {zoom}')
    })

    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    expect(screen.getByRole('status')).toHaveTextContent('The map is not available right now.')
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeInTheDocument()
  })

  it('survives a malformed tile address when the day changes and when it is removed (UC-04 A2)', () => {
    // Leaflet itself refuses this address ({zoom} is not one of its names), nothing is stubbed.
    const malformed = 'https://tiles.example/{zoom}/{x}/{y}.png'
    const maps = vi.spyOn(L, 'map')
    const { rerender, unmount } = render(
      <RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" tileUrl={malformed} />,
    )
    expect(screen.getByRole('status')).toHaveTextContent('The map is not available right now.')

    rerender(<RouteMap points={dayPoints(STORED, 2)} label="Map of day 2" tileUrl={malformed} />)
    expect(screen.getByRole('region', { name: 'Map of day 2' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeInTheDocument()

    expect(() => unmount()).not.toThrow()
    // The address is refused before a map is built, so no half-built map is left behind.
    expect(maps).not.toHaveBeenCalled()
  })

  it.each([
    'https://{s}.tiles.example/{z}/{x}/{-y}{r}.png',
    'https://tiles.example/{z}/{x}/{y}.png?max={maxZoom}',
    'https://tiles.example/{tileSize}/{z}/{x}/{y}.png',
  ])('draws the map with the names Leaflet fills in, its options and their defaults too: %s', (tileUrl) => {
    const maps = vi.spyOn(L, 'map')

    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" tileUrl={tileUrl} />)

    expect(maps).toHaveBeenCalledOnce()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('stays on the page when Leaflet fails to remove the map', () => {
    const remove = L.Map.prototype.remove
    vi.spyOn(L.Map.prototype, 'remove').mockImplementation(function (this: L.Map) {
      remove.call(this) // so this test leaves no map behind
      throw new TypeError('half built')
    })
    const { unmount } = render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    expect(() => unmount()).not.toThrow()
  })

  it('takes the hidden zoom buttons out of the tab order while the notice is shown (NFR-20)', () => {
    const tiles = vi.spyOn(L, 'tileLayer')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    const canvas = screen.getByRole('button', { name: 'Zoom in' }).closest('.route-map-canvas')
    expect(canvas).not.toHaveAttribute('inert')

    act(() => {
      tiles.mock.results[0].value.fire('tileerror')
    })
    expect(canvas).toHaveAttribute('inert')
    // The credit stays reachable: it is outside the part that is switched off.
    expect(screen.getByRole('link', { name: 'OpenStreetMap' }).closest('[inert]')).toBeNull()

    act(() => {
      tiles.mock.results[0].value.fire('tileload')
    })
    expect(canvas).not.toHaveAttribute('inert')
  })
})
