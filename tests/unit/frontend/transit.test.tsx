/**
 * Public transport suggestions next to the legs of a route (FR-69, R17 #177, @SC-11): the route
 * is shown at once and never waits for them; each leg shows its rides or a short notice; the
 * rides' paths are drawn on the map in their lines' colours with the credit "via Google"; the
 * route's own legs, times and costs stay as they are.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import L from 'leaflet'
import { afterEach, describe, expect, it, vi, type MockInstance } from 'vitest'

import type { RouteResult } from '@/api/savedRoutes'
import type { RouteTransit, TransitLeg, TransitLoader, TransitSuggestion } from '@/api/transit'
import { chooseLanguage } from '@/i18n'
import { dayPoints } from '@/routes/mapPoints'
import { RouteMap, type MapLeg } from '@/routes/RouteMap'
import { RouteView } from '@/routes/RouteView'
import {
  legNotice,
  legPaths,
  lineColors,
  luminance,
  mapsUrl,
  suggestionText,
  tipDirection,
} from '@/routes/transitFormat'

import { STORED } from './storedRoute'

afterEach(() => {
  chooseLanguage('en')
  vi.restoreAllMocks()
})

const BY_TRAM: TransitSuggestion = {
  minutes: 26,
  walking_minutes: 9,
  distance_meters: 3105,
  walks: [
    [
      [41.0108, 28.9813],
      [41.01262, 28.981],
    ],
    [
      [41.02218, 28.97636],
      [41.0257, 28.9741],
    ],
  ],
  lines: [
    {
      name: 'T1',
      vehicle: 'TRAM',
      color: '#1f5faa',
      from_stop: 'Gülhane',
      to_stop: 'Karaköy',
      stop_count: 3,
      minutes: 11,
      path: [
        [41.01262, 28.981],
        [41.02218, 28.97636],
      ],
    },
  ],
}

const TWO_RIDES: TransitSuggestion = {
  ...BY_TRAM,
  minutes: 41,
  lines: [
    BY_TRAM.lines[0],
    {
      name: null,
      vehicle: 'FERRY',
      color: null,
      from_stop: 'Karaköy',
      to_stop: 'Kadıköy',
      stop_count: 1,
      minutes: 20,
      path: [
        [41.02218, 28.97636],
        [40.99, 29.02],
      ],
    },
  ],
}

function leg(
  to_position: number,
  status: TransitLeg['status'],
  from: number | null = 11,
  to = 12,
): TransitLeg {
  return {
    day_number: 1,
    from_place_id: from,
    to_place_id: to,
    to_position,
    status,
    suggestion: status === 'suggested' ? BY_TRAM : null,
  }
}

const DAY_ONE: RouteTransit = {
  available: true,
  legs: [leg(2, 'suggested'), leg(4, 'no_transit', 12, 13)],
}

const load = () =>
  vi.fn<() => Promise<RouteResult>>().mockResolvedValue({ ok: true, route: STORED })
const save = () => vi.fn().mockResolvedValue({ ok: true, route: STORED })

function setup(loadTransit: TransitLoader) {
  render(<RouteView load={load()} save={save()} onBack={vi.fn()} loadTransit={loadTransit} />)
}

const stop = (name: string) => within(screen.getByRole('listitem', { name }))
const way = (name: string) => within(screen.getByRole('listitem', { name: `Way to ${name}` }))

describe('suggestionText', () => {
  it('names each ride with its line, stops and the whole time with the walks', () => {
    expect(suggestionText(BY_TRAM)).toBe('Public transport ~26 min: T1 Gülhane → Karaköy, 3 stops')
  })

  it('joins several rides and names a line without a name by its vehicle', () => {
    expect(suggestionText(TWO_RIDES)).toBe(
      'Public transport ~41 min: T1 Gülhane → Karaköy, 3 stops; then Ferry Karaköy → Kadıköy, 1 stop',
    )
  })

  it('is in Turkish when the traveler chose Turkish (NFR-31)', () => {
    chooseLanguage('tr')
    expect(suggestionText(BY_TRAM)).toBe('Toplu taşıma ~26 dk: T1 Gülhane → Karaköy, 3 durak')
  })
})

describe('legNotice', () => {
  it.each([
    ['walking_shorter', 'Walking is as fast as public transport here'],
    ['no_transit', 'No public transport connection for this leg'],
    ['limit_reached', "Today's public transport lookups are used up"],
    ['unavailable', 'Public transport did not answer for this leg'],
  ] as const)('says why %s has no suggestion', (status, text) => {
    expect(legNotice(status)).toBe(text)
  })
})

describe('legPaths', () => {
  it("takes the suggestion of the leg that arrives at a visit: its walks and its rides' colours", () => {
    const transit: RouteTransit = {
      available: true,
      legs: [
        { ...leg(2, 'suggested'), suggestion: TWO_RIDES },
        { ...leg(4, 'suggested', 12, 13), suggestion: BY_TRAM },
        { ...leg(2, 'suggested'), day_number: 2 },
      ],
    }

    expect(legPaths(transit, 1, 2)).toEqual({
      rides: [
        { color: '#1f5faa', points: BY_TRAM.lines[0].path },
        { color: null, points: TWO_RIDES.lines[1].path },
      ],
      walks: BY_TRAM.walks,
    })
    expect(legPaths(transit, 1, 1)).toBeUndefined()
    expect(legPaths({ available: true, legs: [leg(4, 'no_transit')] }, 1, 4)).toBeUndefined()
    expect(legPaths(undefined, 1, 2)).toBeUndefined()
  })
})

describe('RouteView with public transport', () => {
  it('shows the route at once and asks for the suggestions once (FR-69)', async () => {
    const loadTransit = vi.fn<TransitLoader>(() => new Promise(() => {}))
    setup(loadTransit)

    expect(await screen.findByRole('heading', { name: 'Cultural Istanbul' })).toBeInTheDocument()
    expect(screen.getByText('Looking up public transport…')).toBeInTheDocument()
    expect(way('Topkapı Palace').getByText('Walk 8 min')).toBeInTheDocument()
    // Asked right after the route is drawn, once.
    await waitFor(() => expect(loadTransit).toHaveBeenCalledExactlyOnceWith(STORED))
  })

  it('shows a suggestion under its leg and a notice under a leg without one', async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))

    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    expect(
      await way('Topkapı Palace').findByText(
        'Public transport ~26 min: T1 Gülhane → Karaköy, 3 stops',
      ),
    ).toBeInTheDocument()
    const museum = way('İstanbul Arkeoloji Müzeleri')
    expect(museum.getByText('No public transport connection for this leg')).toBeInTheDocument()
    expect(screen.getAllByText(/via Google/).length).toBeGreaterThan(0)
    expect(screen.queryByText('Looking up public transport…')).not.toBeInTheDocument()
  })

  it('calls a driving leg a taxi or car ride, since most travelers have no car', async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))

    const galata = way('Galata Tower')
    expect(galata.getByText(/by taxi or car 25 min/)).toBeInTheDocument()
    expect(galata.queryByText(/\bdrive\b/i)).toBeNull()

    act(() => chooseLanguage('tr'))
    expect(galata.getByText(/taksi\/araçla 25 dk/)).toBeInTheDocument()
  })

  it('shows a suggestion under the leg from the accommodation too', async () => {
    const fromStay = { ...DAY_ONE, legs: [leg(1, 'suggested', null, 11), ...DAY_ONE.legs] }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: fromStay }))

    const first = within(
      await screen.findByRole('listitem', { name: 'Way to Sultan Ahmed Mosque' }),
    )
    expect(await first.findByText(/Public transport ~26 min/)).toBeInTheDocument()
    expect(first.getByText('From your accommodation · walk 6 min')).toBeInTheDocument()
  })

  it('lays a suggestion out like the map card: line badges, from → to, time and stops', async () => {
    const twoRides = { ...DAY_ONE, legs: [{ ...leg(2, 'suggested'), suggestion: TWO_RIDES }] }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: twoRides }))
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })

    const row = await waitFor(() => {
      const found = document.querySelector<HTMLElement>(
        '.stop-connector[data-leg-to="12"] .stop-transit',
      )
      expect(found).not.toBeNull()
      return found!
    })
    const badges = [...row.querySelectorAll<HTMLElement>('.leg-badge')]
    expect(badges.map((b) => b.textContent)).toEqual(['T1', 'Ferry'])
    expect(badges[0].style.background).toBe('rgb(31, 95, 170)')
    expect(within(row).getByText('Gülhane → Kadıköy')).toBeInTheDocument()
    expect(within(row).getByText('~41 min · 4 stops')).toBeInTheDocument()
  })

  it('chooses a leg from the list: the row is marked and the map flies to it', async () => {
    const flies = vi.spyOn(L.Map.prototype, 'flyToBounds').mockReturnThis()
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)
    flies.mockClear()

    const jumps = vi.spyOn(L.Map.prototype, 'panInside')
    fireEvent.click(way('Topkapı Palace').getByRole('button'))

    await waitFor(() =>
      expect(screen.getByRole('listitem', { name: 'Way to Topkapı Palace' })).toHaveAttribute(
        'data-active',
        'true',
      ),
    )
    expect(flies).toHaveBeenCalled()
    // One smooth move: no jump to the pin before the flight.
    expect(jumps).not.toHaveBeenCalled()
  })

  it('links a suggestion to Google Maps for step-by-step directions on the day', async () => {
    const fromStay = { ...DAY_ONE, legs: [leg(1, 'suggested', null, 11), ...DAY_ONE.legs] }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: fromStay }))
    await screen.findAllByText(/Public transport ~26 min/)

    const { lat, lon } = STORED.places['12']
    const mosque = STORED.places['11']
    const link = await way('Topkapı Palace').findByRole('link', { name: /Google Maps/ })
    expect(link).toHaveAttribute('href', mapsUrl([mosque.lat, mosque.lon], [lat, lon]))
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', expect.stringContaining('noopener'))
    const stay = STORED.trip.accommodation!
    expect(way('Sultan Ahmed Mosque').getByRole('link', { name: /Google Maps/ })).toHaveAttribute(
      'href',
      mapsUrl([stay.lat, stay.lon], [mosque.lat, mosque.lon]),
    )
    // A leg without a suggestion has no link.
    expect(way('İstanbul Arkeoloji Müzeleri').queryByRole('link')).toBeNull()
  })

  it("keeps the route's own legs, times and costs (FR-69)", async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))

    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    const palace = way('Topkapı Palace')
    await palace.findByText(/Public transport ~26 min/)
    expect(palace.getByText('Walk 8 min')).toBeInTheDocument()
    expect(stop('Topkapı Palace').getByText('₺2,400')).toBeInTheDocument()
    const day = within(screen.getByRole('region', { name: 'Day 1 totals' }))
    expect(day.getByText('21 min')).toBeInTheDocument()
  })

  it('says once that transit information is not available, without notices per leg', async () => {
    const off: RouteTransit = {
      available: false,
      legs: [leg(2, 'unavailable'), leg(4, 'unavailable', 12, 13)],
    }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: off }))

    expect(
      await screen.findByText('Public transport information is not available right now.'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/did not answer for this leg/)).not.toBeInTheDocument()
    expect(way('Topkapı Palace').getByText('Walk 8 min')).toBeInTheDocument()
  })

  it('treats a failed request like an unavailable source', async () => {
    setup(
      vi.fn<TransitLoader>().mockResolvedValue({ ok: false, message: 'Network', reload: false }),
    )

    expect(
      await screen.findByText('Public transport information is not available right now.'),
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.queryByText('Looking up public transport…')).not.toBeInTheDocument(),
    )
  })
})

/** The text of a path's small window. */
const tipText = (line: L.Polyline) => {
  const content = line.getTooltip()?.getContent()
  return typeof content === 'string'
    ? content
    : ((content as HTMLElement | undefined)?.textContent ?? '')
}

/** The drawn lines, without the invisible ones that only catch the pointer. */
const visible = (lines: MockInstance<typeof L.polyline>) =>
  lines.mock.calls.filter(([, options]) => options?.opacity !== 0)

describe('lineColors', () => {
  it('keeps a dark line colour with white text', () => {
    expect(lineColors('#1f5faa')).toEqual({ badge: '#1f5faa', text: '#ffffff', path: '#1f5faa' })
  })

  it('gives a light line colour dark text and a darker path, so both can be read', () => {
    const colors = lineColors('#ffe500')
    expect(colors.badge).toBe('#ffe500')
    expect(colors.text).toBe('#1c2a44')
    expect(luminance(colors.path)).toBeLessThanOrEqual(0.45)
    expect(colors.path).not.toBe('#ffe500')
  })

  it('uses the default colour for a line without one', () => {
    expect(lineColors(null)).toEqual({ badge: '#8a3fb0', text: '#ffffff', path: '#8a3fb0' })
  })
})

describe('mapsUrl', () => {
  it("opens the leg in Google Maps' public transport directions", () => {
    expect(mapsUrl([41.0054, 28.9768], [41.0115, 28.9834])).toBe(
      'https://www.google.com/maps/dir/?api=1&origin=41.0054%2C28.9768&destination=41.0115%2C28.9834&travelmode=transit',
    )
  })
})

describe('tipDirection', () => {
  const map = { x: 800, y: 600 }
  const card = { x: 260, y: 150 }

  it('opens above the path where there is room', () => {
    expect(tipDirection({ x: 400, y: 300 }, card, map)).toBe('top')
  })

  it('opens below a path near the top edge, so the card is not cut off', () => {
    expect(tipDirection({ x: 400, y: 100 }, card, map)).toBe('bottom')
  })

  it('opens to the side near the left or right edge', () => {
    expect(tipDirection({ x: 60, y: 300 }, card, map)).toBe('right')
    expect(tipDirection({ x: 760, y: 300 }, card, map)).toBe('left')
  })
})

describe('RouteMap with public transport', () => {
  it('draws each leg in its own style instead of one line through the visits', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const legs: MapLeg[] = [
      { visit: 12, label: 'T1', mode: 'walking', from: a, to: b, transit: legPaths(DAY_ONE, 1, 2) },
      { visit: 13, label: 'Drive 12 min', mode: 'driving', from: b, to: c },
      { visit: 11, label: 'Walk 9 min', mode: 'walking', from: c, to: a },
    ]

    render(<RouteMap points={points} label="Map of day 1" legs={legs} />)

    const options = (part: unknown) =>
      visible(lines)
        .filter(([p]) => JSON.stringify(p) === JSON.stringify(part))
        .at(-1)?.[1]
    // The suggestion replaces the planned walk: its walks dotted, its ride in T1's colour.
    expect(options(BY_TRAM.lines[0].path)).toMatchObject({ color: '#1f5faa' })
    expect(options(BY_TRAM.walks![0])).toMatchObject({ dashArray: expect.any(String) })
    expect(options([a, b])).toBeUndefined()
    // A drive is a plain line; a walk without a suggestion is dotted like the walks to a stop.
    expect(options([b, c])).not.toHaveProperty('dashArray')
    expect(options([c, a])).toMatchObject({ dashArray: expect.any(String) })
    expect(options(points.line)).toBeUndefined()
    expect(screen.getByText(/via Google/)).toBeInTheDocument()
  })

  it('shows every leg faintly and the leg to the chosen visit in full, on top', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const [, second, third] = points.visits.map((v) => v.id)
    const legs: MapLeg[] = [
      {
        visit: second,
        label: 'T1',
        mode: 'walking',
        from: a,
        to: b,
        transit: legPaths(DAY_ONE, 1, 2),
      },
      { visit: third, label: 'Drive 12 min', mode: 'driving', from: b, to: c },
    ]

    const { rerender } = render(
      <RouteMap points={points} label="Map of day 1" legs={legs} selected={1} />,
    )
    const last = (part: unknown) =>
      visible(lines)
        .filter(([p]) => JSON.stringify(p) === JSON.stringify(part))
        .at(-1)?.[1]
    expect(last(BY_TRAM.lines[0].path)?.opacity).toBeGreaterThan(0.8)
    expect(last([b, c])?.opacity).toBeLessThan(0.5)
    // The chosen leg is drawn after the others, so it lies on top.
    expect(JSON.stringify(visible(lines).at(-1)?.[0])).toBe(JSON.stringify(BY_TRAM.lines[0].path))

    rerender(<RouteMap points={points} label="Map of day 1" legs={legs} selected={2} />)

    expect(last(BY_TRAM.lines[0].path)?.opacity).toBeLessThan(0.5)
    expect(last([b, c])?.opacity).toBeGreaterThan(0.8)
  })

  it('names a leg in a small window on hover and chooses its visit on a click', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const onPickLeg = vi.fn()

    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        legs={[{ visit: 12, label: 'Walk 8 min', mode: 'walking', from: a, to: b }]}
        onPickLeg={onPickLeg}
      />,
    )

    const parts = lines.mock.results
      .map((r) => r.value as L.Polyline)
      .filter((line) => tipText(line) === 'Walk 8 min')
    expect(parts.length).toBeGreaterThan(0)
    parts[0].fire('click')
    expect(onPickLeg).toHaveBeenCalledWith(12)
  })

  it('flies to the leg of a newly chosen visit, from its last visit to it', () => {
    // The camera moves smoothly; the animation itself is Leaflet's.
    const fits = vi.spyOn(L.Map.prototype, 'flyToBounds').mockReturnThis()
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const legs: MapLeg[] = [
      { visit: points.visits[1].id, label: 'x', mode: 'walking', from: a, to: b },
      { visit: points.visits[2].id, label: 'y', mode: 'driving', from: b, to: c },
    ]
    const { rerender } = render(
      <RouteMap points={points} label="Map of day 1" legs={legs} selected={0} />,
    )
    fits.mockClear()

    rerender(<RouteMap points={points} label="Map of day 1" legs={legs} selected={2} focus={1} />)

    const bounds = fits.mock.calls.at(-1)?.[0] as L.LatLngBounds
    expect(bounds.contains(L.latLng(b))).toBe(true)
    expect(bounds.contains(L.latLng(c))).toBe(true)
    expect(bounds.contains(L.latLng(a))).toBe(L.latLngBounds([b, c]).contains(L.latLng(a)))

    // After "Fit route", choosing the same visit again flies back to its leg.
    fits.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'Fit route' }))
    expect(fits).toHaveBeenCalledOnce()
    rerender(<RouteMap points={points} label="Map of day 1" legs={legs} selected={2} focus={2} />)
    expect(fits).toHaveBeenCalledTimes(2)
    expect((fits.mock.calls[1][0] as L.LatLngBounds).contains(L.latLng(c))).toBe(true)
  })

  it('makes the pins smaller when the map shows a wide area, so close places overlap less', () => {
    const maps = vi.spyOn(L, 'map')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    const map = maps.mock.results[0].value as L.Map
    const region = screen.getByRole('region', { name: 'Map of day 1' })
    const box = region.querySelector('.leaflet-container')!

    map.setZoom(12, { animate: false })
    expect(box).toHaveClass('zoomed-out')
    map.setZoom(15, { animate: false })
    expect(box).not.toHaveClass('zoomed-out')
  })

  it('shows a transit leg as a card: the time, each ride with its line badge, and the walk', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        legs={[
          {
            visit: 12,
            label: 'x',
            mode: 'driving',
            from: a,
            to: b,
            transit: { rides: [], walks: [] },
            suggestion: TWO_RIDES,
          },
        ]}
      />,
    )

    const card = lines.mock.results
      .map((r) => (r.value as L.Polyline).getTooltip()?.getContent())
      .find((c): c is HTMLElement => c instanceof HTMLElement)!
    // The window is not open, so the card is not in the page yet.
    const view = within(card)
    expect(view.getByText('~41 min')).toBeTruthy()
    expect(view.getByText('Public transport')).toBeTruthy()
    const badges = card.querySelectorAll('.leg-badge')
    expect([...badges].map((b) => b.textContent)).toEqual(['T1', 'Ferry'])
    expect((badges[0] as HTMLElement).style.background).toBe('rgb(31, 95, 170)')
    expect(view.getByText('Gülhane → Karaköy')).toBeTruthy()
    expect(view.getByText('Tram · 3 stops · 11 min')).toBeTruthy()
    expect(view.getByText('9 min walking in all')).toBeTruthy()
  })

  it('opens the small window only over the leg to the chosen visit; a faint leg is still clickable', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const onPickLeg = vi.fn()
    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        selected={1}
        onPickLeg={onPickLeg}
        legs={[
          { visit: points.visits[1].id, label: 'Walk 8 min', mode: 'walking', from: a, to: b },
          { visit: points.visits[2].id, label: 'Drive 12 min', mode: 'driving', from: b, to: c },
        ]}
      />,
    )

    const hits = lines.mock.results
      .map((r) => r.value as L.Polyline)
      .filter((line) => line.options.opacity === 0)
    // The last drawing; the chosen leg is drawn last.
    const drawn = hits.slice(-2)
    expect(drawn.map(tipText)).toEqual(['', 'Walk 8 min'])
    drawn[0].fire('click')
    expect(onPickLeg).toHaveBeenCalledWith(points.visits[2].id)
  })

  it('hides the paths while the map zooms, so they are not drawn stretched (FR-56)', () => {
    const maps = vi.spyOn(L, 'map')
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)
    const map = maps.mock.results[0].value as L.Map
    const box = screen
      .getByRole('region', { name: 'Map of day 1' })
      .querySelector('.leaflet-container')!

    map.fire('zoomstart')
    expect(box).toHaveClass('map-zooming')
    map.fire('zoomend')
    expect(box).not.toHaveClass('map-zooming')
  })

  it('draws each ride on a white casing, so a light line colour stays visible', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    const transit = legPaths(DAY_ONE, 1, 2)!
    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        legs={[{ visit: 12, label: 'x', mode: 'walking', from: a, to: b, transit }]}
      />,
    )

    const path = JSON.stringify(BY_TRAM.lines[0].path)
    // The last drawing: the casing, then the ride.
    const calls = visible(lines)
      .filter(([p]) => JSON.stringify(p) === path)
      .slice(-2)
    expect(calls.map(([, o]) => o?.color)).toEqual(['#ffffff', '#1f5faa'])
    expect(calls[0][1]!.weight).toBeGreaterThan(calls[1][1]!.weight!)
  })

  it('has no Google credit without a suggestion to draw', () => {
    render(<RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" />)

    expect(screen.queryByText(/via Google/)).not.toBeInTheDocument()
  })
})

describe('RouteView map with public transport', () => {
  it("draws every leg's suggestion from the start, not only the chosen one (FR-69)", async () => {
    const lines = vi.spyOn(L, 'polyline')
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    await waitFor(() =>
      expect(lines.mock.calls.some(([part]) => part === BY_TRAM.lines[0].path)).toBe(true),
    )
  })
})

describe('RouteView list and map together', () => {
  it("writes the map's leg windows in the new language at once (NFR-31)", async () => {
    const lines = vi.spyOn(L, 'polyline')
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    act(() => chooseLanguage('tr'))

    await waitFor(() =>
      expect(
        lines.mock.results.some((r) => /yürüyerek/i.test(tipText(r.value as L.Polyline))),
      ).toBe(true),
    )
  })

  it('scrolls the list to a visit chosen on the map, and to the leg of a chosen path (FR-69)', async () => {
    const scrolled: Element[] = []
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this)
    }
    const markers = vi.spyOn(L, 'marker')
    const lines = vi.spyOn(L, 'polyline')
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    const pin = markers.mock.results
      .map((r) => r.value as L.Marker)
      .find((m) => m.options.title?.endsWith('İstanbul Arkeoloji Müzeleri'))!
    pin.fire('click')
    expect(scrolled.at(-1)).toBe(
      screen.getByRole('listitem', { name: 'İstanbul Arkeoloji Müzeleri' }),
    )

    // The tram leg to Topkapı is faint now (another visit is chosen), but a click still works.
    const tram = () =>
      lines.mock.results
        .map((r) => r.value as L.Polyline)
        .filter(
          (l) =>
            l.options.opacity === 0 &&
            JSON.stringify(
              l.getLatLngs().map((p) => [(p as L.LatLng).lat, (p as L.LatLng).lng]),
            ) === JSON.stringify(BY_TRAM.lines[0].path),
        )
        .at(-1)
    await waitFor(() => expect(tram()).toBeDefined())
    tram()!.fire('click')
    const connector = screen.getByRole('listitem', { name: 'Way to Topkapı Palace' })
    expect(scrolled.at(-1)).toBe(connector)
    await waitFor(() => expect(connector).toHaveAttribute('data-active', 'true'))
  })

  it('stays on the map on a phone, where the list is not beside it', async () => {
    const scroll = vi.fn()
    Element.prototype.scrollIntoView = scroll
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: !query.includes('min-width') }))
    const markers = vi.spyOn(L, 'marker')
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    markers.mock.results
      .map((r) => r.value as L.Marker)
      .find((m) => m.options.title?.endsWith('İstanbul Arkeoloji Müzeleri'))!
      .fire('click')

    expect(scroll).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
  })
})
