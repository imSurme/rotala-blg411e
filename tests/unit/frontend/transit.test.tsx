/**
 * Public transport suggestions next to the legs of a route (FR-69, R17 #177, @SC-11): the route
 * is shown at once and never waits for them; each leg shows its rides or a short notice; the
 * rides' paths are drawn on the map in their lines' colours with the credit "via Google"; the
 * route's own legs, times and costs stay as they are.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import L from 'leaflet'
import { afterEach, describe, expect, it, vi, type MockInstance } from 'vitest'

import type { RouteResult } from '@/api/savedRoutes'
import {
  getTransit,
  type RouteTransit,
  type TransitLeg,
  type TransitLoader,
  type TransitSuggestion,
} from '@/api/transit'
import { saveSession } from '@/auth/session'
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

import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { fakeToken } from './fakeToken'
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
    estimated: false,
  }
}

const DAY_ONE: RouteTransit = {
  version: STORED.version,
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
const connector = (name: string) => screen.getByRole('listitem', { name: `Way to ${name}` })
const way = (name: string) => within(connector(name))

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
      version: STORED.version,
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
    expect(legPaths({ version: 4, available: true, legs: [leg(4, 'no_transit')] }, 1, 4)).toBeUndefined()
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
    await waitFor(() =>
      expect(loadTransit).toHaveBeenCalledExactlyOnceWith(STORED, expect.any(AbortSignal)),
    )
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

  it('shows a suggestion on a trip by car, in the list and on the map, and keeps the car time (SC-11)', async () => {
    const byCar = structuredClone(STORED)
    byCar.trip.transport_mode = 'driving'
    const galata = byCar.route.days[1].stops.find((s) => s.travel_mode === 'driving')!
    const suggested = {
      ...leg(galata.position, 'suggested', null, galata.place_id!),
      day_number: 2,
    }
    const tips = vi.spyOn(L.Layer.prototype, 'bindTooltip')
    render(
      <RouteView
        load={vi.fn<() => Promise<RouteResult>>().mockResolvedValue({ ok: true, route: byCar })}
        save={save()}
        onBack={vi.fn()}
        loadTransit={vi
          .fn<TransitLoader>()
          .mockResolvedValue({ ok: true, data: { ...DAY_ONE, legs: [suggested] } })}
      />,
    )
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))

    const row = way('Galata Tower')
    expect(await row.findByText(/Public transport ~26 min: T1/)).toBeInTheDocument()
    expect(row.getByText(/by taxi or car 25 min/)).toBeInTheDocument()
    expect(screen.getAllByText(/via Google/).length).toBeGreaterThan(0)
    await waitFor(() =>
      expect(
        tips.mock.calls.some(([content]) => (content as HTMLElement).textContent?.includes('T1')),
      ).toBe(true),
    )
  })

  it('shows a suggestion under the leg from the accommodation too', async () => {
    const fromStay = { ...DAY_ONE, legs: [leg(1, 'suggested', null, 11), ...DAY_ONE.legs] }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: fromStay }))

    const first = within(await screen.findByRole('listitem', { name: 'Way to Sultan Ahmed Mosque' }))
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
      expect(connector('Topkapı Palace').closest('.stop-connector')).toHaveAttribute(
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
      version: STORED.version,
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

/** WCAG's contrast ratio of two `#rrggbb` colours. */
const contrast = (x: string, y: string) => {
  const [hi, lo] = [luminance(x), luminance(y)].sort((p, q) => q - p)
  return (hi + 0.05) / (lo + 0.05)
}

/** The drawn lines, without the invisible ones that only catch the pointer. */
const visible = (lines: MockInstance<typeof L.polyline>) =>
  lines.mock.calls.filter(([, options]) => options?.opacity !== 0)

describe('lineColors', () => {
  it('keeps a dark line colour with white text', () => {
    expect(lineColors('#1f5faa')).toEqual({ badge: '#1f5faa', text: '#ffffff', path: '#1f5faa' })
  })

  it('gives a light line colour black text and a darker path, so both can be read', () => {
    const colors = lineColors('#ffe500')
    expect(colors.badge).toBe('#ffe500')
    expect(colors.text).toBe('#000000')
    expect(contrast(colors.path, '#ffffff')).toBeGreaterThanOrEqual(3)
    expect(colors.path).not.toBe('#ffe500')
  })

  it('gives grey black text: white on #aaaaaa was 2.32:1 (#219 review, Celil 10, Hikmet 2)', () => {
    expect(lineColors('#aaaaaa').text).toBe('#000000')
  })

  it('keeps every badge text at 4.5:1 or more and every path at 3:1 on the light map (NFR-20)', () => {
    const steps = Array.from({ length: 18 }, (_, i) => Math.min(255, i * 15))
    const failures: string[] = []
    for (const r of steps)
      for (const g of steps)
        for (const b of steps) {
          const color = '#' + [r, g, b].map((c) => c.toString(16).padStart(2, '0')).join('')
          const { badge, text, path } = lineColors(color)
          if (contrast(badge, text) < 4.5) failures.push(`${color} text ${text}`)
          if (contrast(path, '#ffffff') < 3) failures.push(`${color} path ${path}`)
        }
    expect(failures).toEqual([])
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

  it('draws walks and drives on a white casing too, so the map does not hide them (FR-56)', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        legs={[
          { visit: 12, label: 'Walk 9 min', mode: 'walking', from: a, to: b },
          { visit: 13, label: 'Drive 12 min', mode: 'driving', from: b, to: c },
        ]}
      />,
    )

    for (const [part, color] of [
      [[a, b], '#1f2937'],
      [[b, c], '#2349b8'],
    ]) {
      const [casing, line] = visible(lines)
        .filter(([p]) => JSON.stringify(p) === JSON.stringify(part))
        .slice(-2)
        .map(([, options]) => options!)
      expect(casing.color).toBe('#ffffff')
      expect(casing).not.toHaveProperty('dashArray')
      expect(line.color).toBe(color)
      // At least 1.5 px of white on each side.
      expect(casing.weight! - line.weight!).toBeGreaterThanOrEqual(3)
    }
  })

  it('keeps the legs to the other visits readable while one is chosen (FR-56)', () => {
    const lines = vi.spyOn(L, 'polyline')
    const points = dayPoints(STORED, 1)
    const [a, b, c] = points.visits.map((v) => [v.lat, v.lon] as [number, number])
    render(
      <RouteMap
        points={points}
        label="Map of day 1"
        selected={1}
        legs={[
          { visit: 12, label: 'Walk 9 min', mode: 'walking', from: a, to: b },
          { visit: 13, label: 'Drive 12 min', mode: 'driving', from: b, to: c },
        ]}
      />,
    )

    const other = visible(lines)
      .filter(([p]) => JSON.stringify(p) === JSON.stringify([b, c]))
      .at(-1)![1]!
    expect(other.opacity).toBeGreaterThanOrEqual(0.4)
    expect(other.opacity).toBeLessThan(0.5)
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
    const row = connector('Topkapı Palace').closest('.stop-connector')
    expect(scrolled.at(-1)).toBe(row)
    await waitFor(() => expect(row).toHaveAttribute('data-active', 'true'))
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

// --- #219 review: version, reloading, aborting, limits, dates, accessibility --------------------

/** Version 5: Topkapı Palace removed from day 1, so the legs to it and from it are gone. */
function withoutPalace(): typeof STORED {
  const next = structuredClone(STORED)
  next.version = STORED.version + 1
  const day = next.route.days[0]
  day.stops = day.stops.filter((s) => s.place_id !== 12).map((s, i) => ({ ...s, position: i + 1 }))
  return next
}

/** A promise the test resolves when it wants to. */
function later<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((r) => (resolve = r))
  return { promise, resolve }
}

const FROM_STAY: RouteTransit = {
  ...DAY_ONE,
  legs: [leg(1, 'suggested', null, 11), ...DAY_ONE.legs],
}

/** Renders the route and applies a text edit whose result is `next`. */
async function editTo(next: typeof STORED, loadTransit: TransitLoader) {
  const user = userEvent.setup()
  render(
    <RouteView
      load={load()}
      save={save()}
      onBack={vi.fn()}
      loadTransit={loadTransit}
      editText={async () => ({
        ok: true,
        data: { status: 'applied', route: next, changes: [], notices: [] },
      })}
    />,
  )
  await screen.findByRole('heading', { name: 'Cultural Istanbul' })
  return async () => {
    await user.type(await screen.findByLabelText('Describe a change'), 'Remove Topkapı Palace')
    await user.click(screen.getByRole('button', { name: 'Apply change' }))
    await waitFor(() =>
      expect(screen.queryByRole('listitem', { name: 'Way to Topkapı Palace' })).toBeNull(),
    )
  }
}

describe('RouteView suggestions and the route version (#219 review, Celil 3, Hikmet 3, 4, 9)', () => {
  it('drops an answer for another version than the one shown', async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: { ...DAY_ONE, version: 3 } }))

    expect(
      await screen.findByText('Public transport information is not available right now.'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/Public transport ~26 min/)).not.toBeInTheDocument()
  })

  it('asks again after a change, for the new version, and aborts the old request', async () => {
    const first = later<Awaited<ReturnType<TransitLoader>>>()
    const loadTransit = vi
      .fn<TransitLoader>()
      .mockReturnValueOnce(first.promise)
      .mockReturnValue(new Promise(() => {}))
    const next = withoutPalace()
    const apply = await editTo(next, loadTransit)

    await apply()

    await waitFor(() => expect(loadTransit).toHaveBeenCalledTimes(2))
    expect(loadTransit.mock.calls[1][0]).toBe(next)
    expect(loadTransit.mock.calls[0][1]?.aborted).toBe(true)
    expect(loadTransit.mock.calls[1][1]?.aborted).toBe(false)
  })

  it('clears every suggestion in the render that shows the new version (#219 re-review)', async () => {
    // Celil: a kept suggestion could be stale (another departure, end, walk or travel mode), and
    // a replaced stop briefly got the old one. Even the unchanged leg from the accommodation goes.
    const loadTransit = vi
      .fn<TransitLoader>()
      .mockResolvedValueOnce({ ok: true, data: FROM_STAY })
      .mockReturnValue(new Promise(() => {}))
    const apply = await editTo(withoutPalace(), loadTransit)
    await way('Sultan Ahmed Mosque').findByText(/Public transport ~26 min/)

    await apply()

    expect(screen.queryByText(/Public transport ~26 min/)).not.toBeInTheDocument()
    expect(screen.queryByText('No public transport connection for this leg')).toBeNull()
    expect(screen.getAllByText('Looking up public transport…').length).toBeGreaterThan(0)
  })

  it('drops a reply that comes after the route has changed', async () => {
    const first = later<Awaited<ReturnType<TransitLoader>>>()
    const loadTransit = vi
      .fn<TransitLoader>()
      .mockReturnValueOnce(first.promise)
      .mockResolvedValue({ ok: true, data: { version: 5, available: true, legs: [] } })
    const apply = await editTo(withoutPalace(), loadTransit)
    await apply()
    await waitFor(() => expect(loadTransit).toHaveBeenCalledTimes(2))

    await act(async () => first.resolve({ ok: true, data: FROM_STAY }))

    expect(screen.queryByText(/Public transport ~26 min/)).not.toBeInTheDocument()
  })

  it('aborts the request when the route is closed', async () => {
    const loadTransit = vi.fn<TransitLoader>(() => new Promise(() => {}))
    const { unmount } = render(
      <RouteView load={load()} save={save()} onBack={vi.fn()} loadTransit={loadTransit} />,
    )
    await waitFor(() => expect(loadTransit).toHaveBeenCalled())

    unmount()

    expect(loadTransit.mock.calls[0][1]?.aborted).toBe(true)
  })
})

describe("RouteView with Google's limit or a moved date (#219 review, Celil 7, 8)", () => {
  it("shows the limit's notice under each leg when every lookup was refused (SC-11)", async () => {
    const limited: RouteTransit = {
      version: STORED.version,
      available: false,
      legs: [leg(2, 'limit_reached'), leg(4, 'limit_reached', 12, 13)],
    }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: limited }))
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })

    expect(
      await way('Topkapı Palace').findByText("Today's public transport lookups are used up"),
    ).toBeInTheDocument()
    expect(
      way('İstanbul Arkeoloji Müzeleri').getByText("Today's public transport lookups are used up"),
    ).toBeInTheDocument()
    expect(
      screen.queryByText('Public transport information is not available right now.'),
    ).not.toBeInTheDocument()
  })

  it('says when a suggestion is for another date than the trip, in the list and on the map', async () => {
    const lines = vi.spyOn(L, 'polyline')
    const moved = { ...DAY_ONE, legs: [{ ...leg(2, 'suggested'), estimated: true }] }
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: moved }))
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })

    expect(
      await way('Topkapı Palace').findByText(
        'Times of the same weekday and hour soon, not of your trip date',
      ),
    ).toBeInTheDocument()
    // Only the chosen leg opens its window on the map.
    fireEvent.click(way('Topkapı Palace').getByRole('button'))
    await waitFor(() =>
      expect(
        lines.mock.results.some((r) =>
          /not of your trip date/.test(tipText(r.value as L.Polyline)),
        ),
      ).toBe(true),
    )

    act(() => chooseLanguage('tr'))
    expect(
      within(screen.getByRole('listitem', { name: 'Topkapı Sarayı için yol' })).getByText(
        'Gezi tarihin değil, yakın bir tarihte aynı gün ve saat esas alındı',
      ),
    ).toBeInTheDocument()
  })

  it("marks an estimated leg in the map's window as the list does (Hikmet 5)", async () => {
    const lines = vi.spyOn(L, 'polyline')
    const route = structuredClone(STORED)
    route.route.warnings = [{ code: 'TRAVEL_ESTIMATED', day: 1, position: 2 }]
    render(
      <RouteView
        load={vi.fn().mockResolvedValue({ ok: true, route })}
        save={save()}
        onBack={vi.fn()}
        loadTransit={() => new Promise(() => {})}
      />,
    )
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    expect(way('Topkapı Palace').getByText('Walk 8 min · estimated')).toBeInTheDocument()
    fireEvent.click(way('Topkapı Palace').getByRole('button'))

    await waitFor(() =>
      expect(
        lines.mock.results.some((r) => tipText(r.value as L.Polyline) === 'Walk 8 min · estimated'),
      ).toBe(true),
    )
  })
})

describe('RouteView legs for screen readers and in Turkish (#219 review, Hikmet 6, 7)', () => {
  // axe's "list" rule: an <ol> holds only <li> elements that keep their list item role. A leg
  // with role="none" (tried for Hikmet 7) broke it on the route view in every e2e size.
  it('keeps the stop list a valid list: only list items, none with another role', async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    const list = document.querySelector<HTMLElement>('.stop-list')!
    const children = [...list.children]
    expect(children.map((child) => child.tagName)).toEqual(children.map(() => 'LI'))
    expect(children.filter((child) => child.hasAttribute('role'))).toEqual([])
    // Day 1: three visits, two meals and the three legs between the visits.
    expect(list.querySelectorAll(':scope > .stop')).toHaveLength(5)
    expect(within(list).getAllByRole('listitem', { name: /^Way to / })).toHaveLength(3)
  })

  it('names each Google Maps link by its leg and says it opens a new tab', async () => {
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findByText(/Public transport ~26 min/)

    expect(
      screen.getByRole('link', { name: 'Open the way to Topkapı Palace in Google Maps (new tab)' }),
    ).toBeInTheDocument()

    act(() => chooseLanguage('tr'))
    expect(
      screen.getByRole('link', {
        // "için" avoids a case suffix after the name (Hikmet 6).
        name: "Topkapı Sarayı için yolu Google Haritalar'da aç (yeni sekme)",
      }),
    ).toBeInTheDocument()
  })

  it('reads naturally in Turkish: the source and the name of a leg', async () => {
    chooseLanguage('tr')
    setup(vi.fn<TransitLoader>().mockResolvedValue({ ok: true, data: DAY_ONE }))
    await screen.findAllByText(/Toplu taşıma ~26 dk/)

    expect(screen.getByRole('listitem', { name: 'Topkapı Sarayı için yol' })).toBeInTheDocument()
    expect(screen.getAllByText(/Kaynak: Google/).length).toBeGreaterThan(0)
    expect(screen.queryByText(/via Google/)).not.toBeInTheDocument()
  })

  it('lets the line badges of a leg wrap on a narrow phone (NFR-19)', () => {
    // The tests run in frontend/ (npm test).
    const css = readFileSync(resolve(process.cwd(), 'src/styles/routes.css'), 'utf8')
    const rule = css.match(/\.leg-badges\s*\{[^}]*\}/)?.[0] ?? ''
    expect(rule).toMatch(/flex-wrap:\s*wrap/)
  })
})

describe('getTransit (#219 review, Celil 3, Hikmet 3)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('sends the version shown and the abort signal, and checks the answer has a version', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify(DAY_ONE), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    vi.stubGlobal('fetch', fetchMock)
    saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
    const controller = new AbortController()

    const result = await getTransit(STORED, controller.signal)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}/transit?version=${STORED.version}`)
    expect(init?.signal).toBe(controller.signal)
    expect(result).toEqual({ ok: true, data: DAY_ONE })
  })

  it('refuses an answer without a version', async () => {
    const { version: _, ...unversioned } = DAY_ONE
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof fetch>()
        .mockResolvedValue(
          new Response(JSON.stringify(unversioned), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        ),
    )
    saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')

    expect((await getTransit(STORED)).ok).toBe(false)
  })
})
