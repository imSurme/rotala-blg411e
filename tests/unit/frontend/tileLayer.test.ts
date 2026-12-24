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
  drawn.fire('part')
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
  drawn.fire('part')
  drawn.fire('failed')
  expect(map.hasLayer(drawn)).toBe(true)
  expect(pictures()).toEqual([])
})

/** The picture-tile layer on the map now. */
function pictureLayer(): L.TileLayer | undefined {
  let found: L.TileLayer | undefined
  map.eachLayer((layer) => {
    if (layer instanceof L.TileLayer) found = layer
  })
  return found
}

/** The default map, drawn once, after which `times` parts in a row do not arrive. */
async function cutOff(times: number) {
  const page = await shown()
  drawn.fire('part')
  for (let i = 0; i < times; i++) drawn.fire('failed')
  return page
}

it('changes to OpenStreetMap tiles when OpenFreeMap stops answering later (NFR-04)', async () => {
  await cutOff(4)
  // The drawn map stays until the first tile is there, so the traveler never sees an empty map.
  expect(map.hasLayer(drawn)).toBe(true)
  pictureLayer()!.fire('tileload')
  expect(map.hasLayer(drawn)).toBe(false)
  // From here a lost tile is only a lost tile.
  pictureLayer()!.fire('tileerror')
  expect(pictures()).toEqual([OSM_TILES])
})

it('gives up on OpenStreetMap tiles that never answer', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await cutOff(4)
  expect(pictures()).toEqual([OSM_TILES])
  vi.advanceTimersByTime(8000)
  expect(pictures()).toEqual([])
  expect(map.hasLayer(drawn)).toBe(true)
})

it('stays with OpenFreeMap when it answers again in the meantime', async () => {
  await cutOff(4)
  drawn.fire('part')
  expect(pictures()).toEqual([])
  expect(map.hasLayer(drawn)).toBe(true)
})

it('adds nothing to a map that was closed after it was drawn', async () => {
  const { layer } = await cutOff(0)
  layer.remove()
  for (let i = 0; i < 4; i++) drawn.fire('failed')
  const left = (layer as L.LayerGroup).getLayers()
  expect(left.filter((l) => l instanceof L.TileLayer)).toEqual([])
})

it('ends a try of the OpenStreetMap tiles when the map is closed', async () => {
  const { layer } = await cutOff(4)
  layer.remove()
  const left = (layer as L.LayerGroup).getLayers()
  expect(left.filter((l) => l instanceof L.TileLayer)).toEqual([])
})

it('adds the OpenStreetMap tiles only once when many parts fail at the start', async () => {
  await shown()
  for (let i = 0; i < 6; i++) drawn.fire('failed')
  expect(pictures()).toEqual([OSM_TILES])
})

it('keeps the drawn map when both map servers are gone later', async () => {
  const { events } = await cutOff(4)
  pictureLayer()!.fire('tileerror')
  expect(map.hasLayer(drawn)).toBe(true)
  expect(pictures()).toEqual([])
  expect(events).toEqual(['tileload', 'tileerror'])
  // It tries again when more parts fail.
  for (let i = 0; i < 4; i++) drawn.fire('failed')
  expect(pictures()).toEqual([OSM_TILES])
})

it('counts only failures in a row', async () => {
  await cutOff(3)
  drawn.fire('part')
  for (let i = 0; i < 3; i++) drawn.fire('failed')
  expect(pictures()).toEqual([])
})

it('does not wait for a silent OpenFreeMap forever', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await shown()
  vi.advanceTimersByTime(8000)
  expect(pictures()).toEqual([OSM_TILES])
})

it('waits for the rest of a map that arrives slowly', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await shown()
  drawn.fire('part')
  // One lost part is no reason to give up a map that is arriving.
  drawn.fire('failed')
  vi.advanceTimersByTime(30_000)
  expect(map.hasLayer(drawn)).toBe(true)
  expect(pictures()).toEqual([])
})

it('counts the silence from the last answer, not from the start', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await shown()
  vi.advanceTimersByTime(6000)
  drawn.fire('answer')
  vi.advanceTimersByTime(6000)
  expect(pictures()).toEqual([])
  vi.advanceTimersByTime(3000)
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

it('names districts, water and stations, and streets only when zoomed in close', () => {
  const words = mapStyle.layers.filter((layer) => layer.type === 'symbol')
  const named = words.map((layer) =>
    layer.source === 'map' ? layer['source-layer'] : layer.source,
  )
  expect(new Set(named)).toEqual(
    new Set(['place', 'water_name', 'transportation_name', 'straits', 'poi']),
  )
  for (const layer of words)
    if (layer['source-layer'] === 'transportation_name')
      expect(layer.minzoom).toBeGreaterThanOrEqual(16)
})

it('names metro and train stations before tram stops, and no other kind of place', () => {
  const stations = mapStyle.layers.filter(
    (layer) => 'source-layer' in layer && layer['source-layer'] === 'poi',
  )
  const shown = (kind: string) =>
    stations.find((layer) => JSON.stringify('filter' in layer && layer.filter).includes(`"${kind}"`))
  for (const layer of stations)
    expect(JSON.stringify('filter' in layer && layer.filter)).toContain('"railway"')
  for (const kind of ['station', 'subway', 'halt'])
    expect(shown(kind)?.minzoom, kind).toBeLessThan(shown('tram_stop')?.minzoom ?? 0)
  expect(shown('subway_entrance')).toBeUndefined()
})

it('draws no road or railway where it runs in a tunnel, such as under the Bosphorus', () => {
  const ways = mapStyle.layers.filter(
    (layer) => 'source-layer' in layer && layer['source-layer'] === 'transportation',
  )
  expect(ways.length).toBeGreaterThan(0)
  const noTunnel = JSON.stringify(['!=', ['get', 'brunnel'], 'tunnel'])
  for (const way of ways)
    expect(JSON.stringify('filter' in way && way.filter), way.id).toContain(noTunnel)
})
