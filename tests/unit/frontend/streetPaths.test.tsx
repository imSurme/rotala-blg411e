/**
 * CR-20 (FR-56, FR-80): walks and drives follow the streets on the map. The route is shown at once
 * with straight lines; the ways of the shown day replace them when they arrive, and any failure
 * leaves the straight lines without a message.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import L from 'leaflet'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi, type MockInstance } from 'vitest'

import { getPaths, type DayPaths, type PathsLoader } from '@/api/paths'
import type { RouteResult, StoredRoute } from '@/api/savedRoutes'
import type { TransitLoader } from '@/api/transit'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'
import { dayPoints } from '@/routes/mapPoints'
import { RouteMap, type MapLeg } from '@/routes/RouteMap'
import { RouteView } from '@/routes/RouteView'

import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

afterEach(() => {
  chooseLanguage('en')
  vi.restoreAllMocks()
})

type Point = [number, number]
const at = (id: number): Point => [STORED.places[id].lat, STORED.places[id].lon]
const STAY: Point = [41.006, 28.976]
const [MOSQUE, PALACE, MUSEUM, TOWER] = [at(11), at(12), at(13), at(14)]
const BEND: Point = [41.0033, 28.9755]
const WAY: Point[] = [MOSQUE, BEND, PALACE]

const DAY_ONE: DayPaths = {
  version: STORED.version,
  day_number: 1,
  legs: [{ to_position: 2, path: WAY }],
}

const NO_TRANSIT = vi.fn<TransitLoader>(() => new Promise(() => {}))
const ready = (data: DayPaths) => ({ ok: true as const, data })
const failed = { ok: false as const, message: 'Boom', reload: false }

function setup(loadPaths: PathsLoader, route: StoredRoute = STORED, loadTransit = NO_TRANSIT) {
  return render(
    <RouteView
      load={vi.fn<() => Promise<RouteResult>>().mockResolvedValue({ ok: true, route })}
      save={vi.fn().mockResolvedValue({ ok: true, route })}
      onBack={vi.fn()}
      loadTransit={loadTransit}
      loadPaths={loadPaths}
    />,
  )
}

type Lines = MockInstance<typeof L.polyline>
const drawn = (lines: Lines, path: unknown) =>
  lines.mock.calls.filter(
    ([p, options]) => options?.opacity !== 0 && JSON.stringify(p) === JSON.stringify(path),
  )

describe('RouteView with street paths (CR-20)', () => {
  it('shows the route with straight lines before the ways arrive, then follows the streets', async () => {
    const lines = vi.spyOn(L, 'polyline')
    let answer = (_: Awaited<ReturnType<PathsLoader>>) => {}
    const loadPaths = vi.fn<PathsLoader>(() => new Promise((resolve) => (answer = resolve)))
    setup(loadPaths)

    expect(await screen.findByRole('heading', { name: 'Cultural Istanbul' })).toBeInTheDocument()
    await waitFor(() => expect(drawn(lines, [MOSQUE, PALACE])).not.toHaveLength(0))
    await waitFor(() =>
      expect(loadPaths).toHaveBeenCalledExactlyOnceWith(STORED, 1, expect.any(AbortSignal)),
    )
    lines.mockClear()

    await act(async () => answer(ready(DAY_ONE)))

    expect(drawn(lines, WAY)).not.toHaveLength(0)
    expect(drawn(lines, [MOSQUE, PALACE])).toHaveLength(0)
    // The legs without a way keep their straight line.
    expect(drawn(lines, [STAY, MOSQUE])).not.toHaveLength(0)
    expect(drawn(lines, [PALACE, MUSEUM])).not.toHaveLength(0)
  })

  it.each([
    ['a failed request', () => Promise.resolve(failed)],
    ['a broken connection', () => Promise.reject(new Error('offline'))],
    ['no way for any leg', () => Promise.resolve(ready({ ...DAY_ONE, legs: [] }))],
    ['another version', () => Promise.resolve(ready({ ...DAY_ONE, version: 3 }))],
    ['another day', () => Promise.resolve(ready({ ...DAY_ONE, day_number: 2 }))],
  ])('keeps the straight lines and says nothing after %s', async (_, answer) => {
    const lines = vi.spyOn(L, 'polyline')
    const loadPaths = vi.fn<PathsLoader>(answer)
    setup(loadPaths)
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    await waitFor(() => expect(loadPaths).toHaveBeenCalled())
    await act(async () => {})

    expect(drawn(lines, [MOSQUE, PALACE])).not.toHaveLength(0)
    expect(drawn(lines, WAY)).toHaveLength(0)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByText('Boom')).toBeNull()
    expect(screen.queryByText(/openrouteservice/)).toBeNull()
  })

  it('asks for a day when it is shown, and only once', async () => {
    const lines = vi.spyOn(L, 'polyline')
    const drive: Point[] = [STAY, BEND, TOWER]
    const loadPaths = vi.fn<PathsLoader>(async (_, day) =>
      ready(
        day === 1
          ? DAY_ONE
          : { ...DAY_ONE, day_number: 2, legs: [{ to_position: 1, path: drive }] },
      ),
    )
    setup(loadPaths)
    await waitFor(() => expect(drawn(lines, WAY)).not.toHaveLength(0))
    expect(loadPaths).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))
    await waitFor(() => expect(drawn(lines, drive)).not.toHaveLength(0))
    expect(loadPaths.mock.calls.map(([, day]) => day)).toEqual([1, 2])

    lines.mockClear()
    fireEvent.click(screen.getByRole('tab', { name: /Day 1/ }))
    await waitFor(() => expect(drawn(lines, WAY)).not.toHaveLength(0))
    expect(drawn(lines, [MOSQUE, PALACE])).toHaveLength(0) // no jump back to a straight line
    expect(loadPaths).toHaveBeenCalledTimes(2)
  })

  it('asks again for a day whose answer was empty, e.g. while the service was busy', async () => {
    const lines = vi.spyOn(L, 'polyline')
    const empty = (day: number) => ready({ ...DAY_ONE, day_number: day, legs: [] })
    const loadPaths = vi
      .fn<PathsLoader>()
      .mockResolvedValueOnce(empty(1))
      .mockResolvedValueOnce(empty(2))
      .mockResolvedValue(ready(DAY_ONE))
    setup(loadPaths)
    await waitFor(() => expect(loadPaths).toHaveBeenCalledOnce())
    await act(async () => {})
    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))
    await waitFor(() => expect(loadPaths).toHaveBeenCalledTimes(2))
    fireEvent.click(screen.getByRole('tab', { name: /Day 1/ }))

    await waitFor(() => expect(drawn(lines, WAY)).not.toHaveLength(0))
    expect(loadPaths).toHaveBeenCalledTimes(3)
  })

  it('stops the request of a day that is no longer shown', async () => {
    const loadPaths = vi.fn<PathsLoader>(() => new Promise(() => {}))
    setup(loadPaths)
    await waitFor(() => expect(loadPaths).toHaveBeenCalled())

    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))

    await waitFor(() => expect(loadPaths).toHaveBeenCalledTimes(2))
    expect(loadPaths.mock.calls[0][2]?.aborted).toBe(true)
    expect(loadPaths.mock.calls[1][2]?.aborted).toBe(false)
  })

  it('drops the ways of the old version after an edit and asks for the new one', async () => {
    const lines = vi.spyOn(L, 'polyline')
    const next = structuredClone(STORED)
    next.version = 5
    next.route.days[0].stops.splice(1, 1) // the palace goes: position 2 is now the meal
    next.route.days[0].stops.forEach((stop, i) => (stop.position = i + 1))
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(JSON.stringify(next), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    )
    saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
    const loadPaths = vi
      .fn<PathsLoader>()
      .mockResolvedValueOnce(ready(DAY_ONE))
      .mockReturnValue(new Promise(() => {}))
    setup(loadPaths)
    await waitFor(() => expect(drawn(lines, WAY)).not.toHaveLength(0))
    lines.mockClear()

    fireEvent.click(screen.getByRole('button', { name: 'Remove Topkapı Palace' }))

    await waitFor(() => expect(loadPaths).toHaveBeenCalledTimes(2))
    expect(loadPaths.mock.calls[1][0].version).toBe(5)
    expect(drawn(lines, [MOSQUE, MUSEUM])).not.toHaveLength(0)
    expect(drawn(lines, WAY)).toHaveLength(0)
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('stops the request when the route is closed', async () => {
    const loadPaths = vi.fn<PathsLoader>(() => new Promise(() => {}))
    const { unmount } = setup(loadPaths)
    await waitFor(() => expect(loadPaths).toHaveBeenCalled())

    unmount()

    expect(loadPaths.mock.calls[0][2]?.aborted).toBe(true)
  })

  it('leaves a public transport suggestion as it is', async () => {
    const lines = vi.spyOn(L, 'polyline')
    const ride: Point[] = [
      [41.0021, 28.9722],
      [41.0024, 28.9729],
    ]
    const loadTransit = vi.fn<TransitLoader>().mockResolvedValue({
      ok: true,
      data: {
        version: STORED.version,
        available: true,
        legs: [
          {
            day_number: 1,
            from_place_id: 11,
            to_place_id: 12,
            to_position: 2,
            status: 'suggested',
            estimated: false,
            suggestion: {
              minutes: 6,
              walking_minutes: 2,
              distance_meters: 900,
              walks: [],
              lines: [
                {
                  name: 'T1',
                  vehicle: 'TRAM',
                  color: '#1f5faa',
                  from_stop: 'A',
                  to_stop: 'B',
                  stop_count: 1,
                  minutes: 4,
                  path: ride,
                },
              ],
            },
          },
        ],
      },
    })
    setup(vi.fn<PathsLoader>().mockResolvedValue(ready(DAY_ONE)), STORED, loadTransit)
    await waitFor(() => expect(drawn(lines, ride)).not.toHaveLength(0))
    lines.mockClear()
    fireEvent.click(screen.getByRole('tab', { name: /Day 2/ }))
    fireEvent.click(screen.getByRole('tab', { name: /Day 1/ }))

    await waitFor(() => expect(drawn(lines, ride)).not.toHaveLength(0))
    expect(drawn(lines, WAY)).toHaveLength(0)
    expect(screen.queryByText(/openrouteservice/)).toBeNull()
  })
})

describe('RouteMap with street paths (CR-20)', () => {
  const walk: MapLeg = {
    visit: 12,
    label: 'Walk 8 min',
    mode: 'walking',
    from: MOSQUE,
    to: PALACE,
    path: WAY,
  }
  const drive: MapLeg = {
    visit: 13,
    label: 'Drive 5 min',
    mode: 'driving',
    from: PALACE,
    to: MUSEUM,
    path: [PALACE, [41.0036, 28.9741], MUSEUM],
  }
  const map = (legs: MapLeg[], props: { focus?: number; selected?: number } = {}) => (
    <RouteMap points={dayPoints(STORED, 1)} label="Map of day 1" legs={legs} {...props} />
  )

  it('keeps the look of a walk and a drive, and the wide line to point at follows the way', () => {
    const lines = vi.spyOn(L, 'polyline')
    render(map([walk, drive]))

    expect(drawn(lines, WAY).at(-1)![1]).toMatchObject({ dashArray: expect.any(String) })
    expect(drawn(lines, drive.path).at(-1)![1]).toMatchObject({ color: '#2349b8' })
    expect(drawn(lines, drive.path).at(-1)![1]).not.toHaveProperty('dashArray')
    const hit = lines.mock.calls.filter(([, options]) => options?.className === 'leg-hit')
    expect(hit.map(([path]) => path)).toEqual(expect.arrayContaining([WAY, drive.path]))
    expect(hit.map(([path]) => path)).not.toContainEqual([MOSQUE, PALACE])
  })

  it('credits openrouteservice only while a way is drawn', () => {
    const { rerender } = render(map([walk, { ...drive, path: undefined }]))
    const credit = screen.getByRole('link', { name: 'openrouteservice' })
    expect(credit).toHaveAttribute('href', 'https://openrouteservice.org/')
    expect(credit.closest('p')).toHaveTextContent('© openrouteservice by HeiGIT')
    // One leg is still a straight line.
    expect(screen.getByText(/Approximate path/)).toBeInTheDocument()

    rerender(map([walk, drive]))
    expect(screen.queryByText(/Approximate path/)).toBeNull()

    rerender(map([{ ...walk, path: undefined }]))
    expect(screen.queryByText(/openrouteservice/)).toBeNull()
    expect(screen.getByText(/Approximate path/)).toBeInTheDocument()
  })

  it('frames the whole way of a chosen leg, also where it leaves the straight line', () => {
    const far: Point = [41.02, 28.99]
    const fly = vi.spyOn(L.Map.prototype, 'flyToBounds').mockReturnThis()
    const legs = [{ ...walk, path: [MOSQUE, far, PALACE] }]
    const { rerender } = render(map(legs, { focus: 0, selected: 1 }))

    rerender(map(legs, { focus: 1, selected: 1 }))

    expect((fly.mock.calls.at(-1)![0] as L.LatLngBounds).contains(far)).toBe(true)
  })
})

describe('the camera and the ways (CR-20, FR-56)', () => {
  const points = dayPoints(STORED, 1)
  const [mosque, palace] = points.visits
  // Far outside the view that shows only the pins.
  const FAR: Point = [41.08, 28.9]
  const straight: MapLeg[] = [
    { visit: mosque.id, mode: 'walking', from: STAY, to: MOSQUE, label: '' },
    { visit: palace.id, mode: 'driving', from: MOSQUE, to: PALACE, label: '' },
  ]
  const along = (...way: Point[]): MapLeg[] => [
    straight[0],
    { ...straight[1], path: [MOSQUE, ...way, PALACE] },
  ]
  const map = (legs: MapLeg[], focus = 0, selectedLeg?: number, card?: ReactNode) => (
    <RouteMap points={points} label="Map" legs={legs} focus={focus} selectedLeg={selectedLeg}>
      {card}
    </RouteMap>
  )
  let width: number
  const open = (legs = straight, card?: ReactNode) => {
    width = 360
    vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(() => width)
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(360)
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(400)
    // No smooth moves: jsdom draws no frames.
    vi.stubGlobal('matchMedia', () => ({
      matches: true,
      addEventListener() {},
      removeEventListener() {},
    }))
    const maps = vi.spyOn(L, 'map')
    const view = render(map(legs, 0, undefined, card))
    return { ...view, camera: maps.mock.results[0].value as L.Map }
  }
  afterEach(() => vi.unstubAllGlobals())

  it('shows the whole way when it arrives', () => {
    const { camera, rerender } = open()
    expect(camera.getBounds().contains(FAR)).toBe(false)

    rerender(map(along(FAR)))

    for (const point of [STAY, MOSQUE, PALACE, FAR])
      expect(camera.getBounds().contains(point), String(point)).toBe(true)
  })

  it("keeps the pins and the ways above the stop's card", () => {
    vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.className === 'floating-stop' ? 220 : 0
    })
    const card = <button type="button" className="floating-stop" />
    const { camera, rerender } = open(straight, card)
    const low = (all: Point[]) => Math.max(...all.map((p) => camera.latLngToContainerPoint(p).y))
    expect(low([STAY, MOSQUE, PALACE])).toBeLessThan(210)

    rerender(map(along([41.0, 28.977]), 0, undefined, card))
    expect(low([STAY, MOSQUE, PALACE, [41.0, 28.977]])).toBeLessThan(214)
  })

  it('keeps the pins and the ways below the Fit route button', () => {
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.classList.contains('fit-map') ? 60 : 300
    })
    const north: Point = [41.03, 28.977]
    const { camera } = open(along(north))
    // Half a pin above the place itself.
    expect(camera.latLngToContainerPoint(north).y - 14).toBeGreaterThanOrEqual(60)
  })

  it('stands still when the way already lies in the view', () => {
    const { camera, rerender } = open()
    const move = vi.fn()
    camera.on('movestart', move)

    rerender(map(along(BEND)))

    expect(move).not.toHaveBeenCalled()
  })

  it("leaves the traveler's own view alone, and Fit route then shows the whole way", () => {
    const { camera, rerender } = open()
    act(() => void camera.setView([41.04, 29], 17, { animate: false }))

    rerender(map(along(FAR)))
    expect(camera.getZoom()).toBe(17)

    fireEvent.click(screen.getByRole('button', { name: 'Fit route' }))
    expect(camera.getBounds().contains(FAR)).toBe(true)
    expect(camera.getBounds().contains(STAY)).toBe(true)
  })

  it('shows the whole way of a leg that was chosen before its way arrived', () => {
    const { camera, rerender } = open()
    rerender(map(straight, 1, palace.id))
    expect(camera.getBounds().contains(FAR)).toBe(false)

    rerender(map(along(FAR), 1, palace.id))
    expect(camera.getBounds().contains(FAR)).toBe(true)

    // Not once the traveler has moved on from the leg.
    act(() => void camera.setView([41.04, 29], 17, { animate: false }))
    rerender(map(along(FAR, BEND), 1, palace.id))
    expect(camera.getZoom()).toBe(17)
  })

  it('waits while the map is behind the list', () => {
    const { camera, rerender } = open()
    const move = vi.fn()
    camera.on('movestart', move)
    width = 0

    rerender(map(along(FAR)))

    expect(move).not.toHaveBeenCalled()
  })

  it('shows the whole path of a public transport suggestion too', () => {
    const { camera, rerender } = open()
    const ride = { points: [MOSQUE, FAR, PALACE], color: null }

    rerender(map([straight[0], { ...straight[1], transit: { walks: [], rides: [ride] } }]))

    expect(camera.getBounds().contains(FAR)).toBe(true)
  })

  it('calls the path approximate only while a leg is a straight line', () => {
    const ride = { points: [MOSQUE, BEND, PALACE], color: null }
    const rides = straight.map((leg) => ({
      ...leg,
      transit: { walks: [], rides: [ride] },
    }))
    const { rerender } = open(rides)
    expect(screen.queryByText(/Approximate path/)).toBeNull()

    rerender(map(straight))
    expect(screen.getByText(/Approximate path/)).toBeInTheDocument()
  })
})

describe('getPaths (CR-20)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  const reply = (body: unknown) =>
    vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify(body), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

  it('asks for the shown version and day, with the abort signal', async () => {
    const fetchMock = reply(DAY_ONE)
    vi.stubGlobal('fetch', fetchMock)
    saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
    const { signal } = new AbortController()

    const result = await getPaths(STORED, 1, signal)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}/paths?version=${STORED.version}&day=1`)
    expect(init?.signal).toBe(signal)
    expect(result).toEqual(ready(DAY_ONE))
  })

  it.each([
    [{ version: 4 }],
    [{ ...DAY_ONE, legs: [null] }],
    [{ ...DAY_ONE, legs: [{ to_position: 2, path: [] }] }],
    [{ ...DAY_ONE, legs: [{ to_position: 2, path: 'a street' }] }],
    [{ ...DAY_ONE, legs: [{ path: WAY }] }],
    [{ ...DAY_ONE, legs: [{ to_position: 2, path: [MOSQUE] }] }],
  ])('refuses an answer of another shape: %j', async (body) => {
    vi.stubGlobal('fetch', reply(body))
    saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')

    expect((await getPaths(STORED, 1)).ok).toBe(false)
  })
})

describe('the privacy notice (CR-20, NFR-15)', () => {
  it.each([
    ['en', /the two ends of each leg/],
    ['tr', /iki ucunun konumu/],
    ['en', /when you open a route[^.]*OpenRouteService/i],
    ['tr', /rotayı açtığında[^.]*OpenRouteService/i],
  ] as const)('says in %s what opening a route sends and keeps: %s', async (language, text) => {
    const words =
      language === 'en' ? (await import('@/i18n/en')).en : (await import('@/i18n/tr')).tr
    expect(JSON.stringify(words)).toMatch(text)
  })
})
