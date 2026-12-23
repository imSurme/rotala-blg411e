/** The map behind both maps: OpenFreeMap, with OpenStreetMap's tiles as its fallback. Tests FR-56, NFR-04 and NFR-29. */
import L from 'leaflet'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { OSM_TILES } from '@/routes/mapPoints'
import { mapStyle } from '@/routes/mapStyle'
import { tileLayer } from '@/routes/tileLayer'

const vector = vi.hoisted(() => ({ make: vi.fn() }))
vi.mock('@/routes/vectorLayer', () => ({ vectorLayer: vector.make }))

/** Stands in for the WebGL layer, which jsdom cannot draw; the browser tests draw the real one. */
let drawn: L.Layer
let map: L.Map

beforeEach(() => {
  drawn = L.layerGroup()
  vector.make.mockReset().mockImplementation(() => drawn)
  map = L.map(document.createElement('div')).setView([41, 29], 12)
})
afterEach(() => {
  map.remove()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function withWebGL() {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    getExtension: () => null,
  } as never)
}

/** The addresses of the picture tiles on the map now. */
function pictures(): string[] {
  const urls: string[] = []
  map.eachLayer((layer) => {
    if (layer instanceof L.TileLayer) urls.push((layer as unknown as { _url: string })._url)
  })
  return urls
}

/** The default map on a page, once its drawing code has arrived. */
async function shown() {
  withWebGL()
  const events: string[] = []
  const layer = tileLayer(undefined)
  layer.on('tileload tileerror', (e) => events.push(e.type)).addTo(map)
  await vi.waitFor(() => expect(vector.make).toHaveBeenCalled())
  await vi.waitFor(() => expect(map.hasLayer(drawn)).toBe(true))
  return { layer, events }
}

it('draws the OpenFreeMap map, and reports it like tiles once it is there', async () => {
  const { events } = await shown()
  expect(pictures()).toEqual([])
  drawn.fire('ready')
  expect(events).toEqual(['tileload'])
})

it('goes back to OpenStreetMap tiles when OpenFreeMap fails before the map is there', async () => {
  const { events } = await shown()
  drawn.fire('failed')
  expect(map.hasLayer(drawn)).toBe(false)
  expect(pictures()).toEqual([OSM_TILES])
  // The page hears of the fallback's own tiles only, so it does not say "unavailable" too early.
  expect(events).not.toContain('tileerror')
})

it('tells the page when the OpenStreetMap tiles fail as well (UC-04 A2)', async () => {
  const { events } = await shown()
  drawn.fire('failed')
  map.eachLayer((layer) => {
    if (layer instanceof L.TileLayer) layer.fire('tileerror')
  })
  expect(events).toEqual(['tileerror'])
})

it('keeps the map that is there when a later part of it fails', async () => {
  await shown()
  drawn.fire('ready')
  drawn.fire('failed')
  expect(map.hasLayer(drawn)).toBe(true)
  expect(pictures()).toEqual([])
})

it('does not wait for a silent OpenFreeMap forever', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await shown()
  vi.advanceTimersByTime(8000)
  expect(pictures()).toEqual([OSM_TILES])
})

it('uses OpenStreetMap tiles when the drawing code cannot start', async () => {
  withWebGL()
  vector.make.mockImplementation(() => {
    throw new Error('no context')
  })
  tileLayer(undefined).addTo(map)
  await vi.waitFor(() => expect(pictures()).toEqual([OSM_TILES]))
})

it('uses OpenStreetMap tiles at once in a browser without WebGL', () => {
  tileLayer(undefined).addTo(map)
  expect(pictures()).toEqual([OSM_TILES])
  expect(vector.make).not.toHaveBeenCalled()
})

it('uses the tiles of the setting instead, OpenStreetMap included', () => {
  withWebGL()
  tileLayer(OSM_TILES).addTo(map)
  expect(pictures()).toEqual([OSM_TILES])
  expect(vector.make).not.toHaveBeenCalled()
})

it('adds nothing to a map that was closed while the drawing code was loading', async () => {
  withWebGL()
  const layer = tileLayer(undefined).addTo(map)
  layer.remove()
  await new Promise((done) => setTimeout(done, 20))
  expect(vector.make).not.toHaveBeenCalled()
  expect(pictures()).toEqual([])
})

it('names districts, and streets only when zoomed in close', () => {
  const words = mapStyle.layers.filter((layer) => layer.type === 'symbol')
  expect(new Set(words.map((layer) => 'source-layer' in layer && layer['source-layer']))).toEqual(
    new Set(['place', 'water_name', 'transportation_name']),
  )
  for (const layer of words)
    if (layer['source-layer'] === 'transportation_name')
      expect(layer.minzoom).toBeGreaterThanOrEqual(16)
})
