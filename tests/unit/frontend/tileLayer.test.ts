/** The map behind both maps: OpenFreeMap, with OpenStreetMap's tiles as its fallback. Tests FR-56, NFR-04 and NFR-29. */
import { featureFilter, validateStyleMin } from '@maplibre/maplibre-gl-style-spec'
import L from 'leaflet'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { OSM_TILES } from '@/routes/mapPoints'
import { SIGNS } from '@/routes/mapSigns'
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

/** The names the map writes for something in the data, at this zoom of MapLibre (Leaflet's - 1). */
const written = (part: string, zoom: number, properties: Record<string, string | number>) =>
  mapStyle.layers
    .filter(
      (layer) =>
        layer.type === 'symbol' &&
        layer['source-layer'] === part &&
        (layer.minzoom ?? 0) <= zoom &&
        featureFilter(layer.filter, 'filter').filter(
          { zoom },
          { type: 1, properties: { name: 'A name', ...properties } },
        ),
    )
    .map((layer) => layer.id)
const place = (kind: string, more = {}) => {
  const [of, subclass] = kind.split('/')
  return { class: of, subclass: subclass ?? of, ...more }
}
const in9Languages = Object.fromEntries(
  ['en', 'de', 'fr', 'es', 'it', 'ru', 'ja', 'ar', 'zh'].map((code) => [`name:${code}`, 'x']),
)

it('is a map style without mistakes', () => {
  expect(validateStyleMin(mapStyle)).toEqual([])
})

it('names districts, islands and water', () => {
  for (const kind of ['town', 'village', 'island'])
    expect(written('place', 11, { class: kind }), kind).toEqual(['district-name'])
  expect(written('place', 13, { class: 'suburb' })).toEqual(['neighbourhood-name'])
  expect(written('water_name', 11, { class: 'bay' })).toEqual(['bay-name'])
  expect(mapStyle.layers.map((layer) => layer.id)).toContain('strait-name')
})

it('names streets only when zoomed in close, the main ones first', () => {
  const main = { class: 'secondary' }
  const side = { class: 'minor' }
  const pedestrian = { class: 'path', subclass: 'pedestrian' }
  for (const street of [main, side, pedestrian])
    expect(written('transportation_name', 14.9, street)).toEqual([])
  expect(written('transportation_name', 15, main)).toEqual(['main-road-name'])
  expect(written('transportation_name', 15, side)).toEqual([])
  expect(written('transportation_name', 15.5, side)).toEqual(['street-name'])
  expect(written('transportation_name', 15.5, pedestrian)).toEqual(['street-name'])
})

it('writes no ferry line and no tunnel on the sea as if it were a street', () => {
  const names: Record<string, string>[] = [
    { class: 'ferry', name: 'Kadıköy - Eminönü' },
    { class: 'trunk', name: 'Avrasya Tüneli' },
    { class: 'path', subclass: 'cycleway', name: 'Sarayburnu - Yedikule Bisiklet/Yaya Yolu' },
  ]
  for (const name of names) expect(written('transportation_name', 18, name), name.name).toEqual([])
})

it('names metro and train stations and ferry piers first, then tram stops, then bus stops', () => {
  for (const kind of ['railway/station', 'railway/subway', 'railway/halt'])
    expect(written('poi', 13, place(kind)), kind).toEqual(['station-name'])
  expect(written('poi', 13, place('ferry_terminal'))).toEqual(['pier-name'])
  expect(written('poi', 13.9, place('railway/tram_stop'))).toEqual([])
  expect(written('poi', 14, place('railway/tram_stop'))).toEqual(['tram-stop-name'])
  expect(written('poi', 15.9, place('bus/bus_stop'))).toEqual([])
  expect(written('poi', 16, place('bus/bus_stop'))).toEqual(['bus-stop-name'])
  expect(written('poi', 18, place('railway/subway_entrance'))).toEqual([])
})

it('names famous sights before those known less, and parks', () => {
  const mosque = (more = {}) => place('place_of_worship/muslim', more)
  const known = mosque({ 'name:en': 'x', 'name:de': 'x', 'name:fr': 'x' })
  expect(written('poi', 14, mosque(in9Languages))).toEqual(['famous-sight-name'])
  expect(written('poi', 14, place('grocery/marketplace', in9Languages))).toEqual([
    'famous-sight-name',
  ])
  expect(written('poi', 14.9, known)).toEqual([])
  expect(written('poi', 15, known)).toEqual(['known-sight-name'])
  expect(written('poi', 15.9, mosque({ 'name:en': 'x' }))).toEqual([])
  expect(written('poi', 16, mosque({ 'name:en': 'x' }))).toEqual(['sight-name'])
  expect(written('poi', 14.5, place('park/park'))).toEqual(['park-name'])
})

it('names no shop, restaurant or hotel, however known or close', () => {
  const kinds = ['shop/gift', 'grocery/supermarket', 'restaurant', 'cafe', 'bar', 'fast_food']
  for (const kind of [...kinds, 'lodging/hotel', 'bank', 'pharmacy', 'parking'])
    expect(written('poi', 18, place(kind, in9Languages)), kind).toEqual([])
})

it('has a drawing for each sign the map asks for', () => {
  const asked = JSON.stringify(
    mapStyle.layers.map((layer) => layer.type === 'symbol' && layer.layout?.['icon-image']),
  )
  for (const sign of Object.keys(SIGNS)) expect(asked).toContain(`"${sign}"`)
  const names = asked.match(/"sign-[^"]+"/g)?.map((name) => name.slice(1, -1)) ?? []
  expect(names.length).toBeGreaterThan(0)
  for (const name of names) expect(Object.keys(SIGNS)).toContain(name)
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
