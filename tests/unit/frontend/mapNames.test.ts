/** The names on the map follow the page's language and its pins (WBS-8.2). Tests FR-56, NFR-31. */
import L from 'leaflet'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { chooseLanguage } from '@/i18n'
import { keepNames } from '@/routes/mapNames'

/** Stands in for MapLibre's map, which jsdom cannot draw. */
class Drawing extends L.Evented {
  setData = vi.fn()
  setGlobalStateProperty = vi.fn()
  getSource = () => ({ setData: this.setData })
}

let map: L.Map
let drawing: Drawing
const frames: (() => void)[] = []
/** What the browser does before it paints. */
const paint = () => frames.splice(0).forEach((run) => run())
const pins = () =>
  (drawing.setData.mock.lastCall?.[0] as GeoJSON.FeatureCollection<GeoJSON.Point>).features.map(
    (pin) => pin.geometry.coordinates,
  )

beforeEach(() => {
  chooseLanguage('en')
  vi.stubGlobal('requestAnimationFrame', (run: () => void) => frames.push(run))
  vi.stubGlobal('cancelAnimationFrame', (id: number) => frames.splice(id - 1, 1))
  map = L.map(document.createElement('div')).setView([41, 29], 12)
  drawing = new Drawing()
  keepNames(map, drawing as never)
})
afterEach(() => {
  map.remove()
  frames.length = 0
  chooseLanguage('en')
  vi.unstubAllGlobals()
})

it('tells the drawing the language of the page, once it can take it', () => {
  chooseLanguage('tr')
  paint()
  expect(drawing.setGlobalStateProperty).not.toHaveBeenCalled()
  drawing.fire('style.load')
  expect(drawing.setGlobalStateProperty).toHaveBeenLastCalledWith('language', 'tr')
  chooseLanguage('en')
  paint()
  expect(drawing.setGlobalStateProperty).toHaveBeenLastCalledWith('language', 'en')
})

it('tells it where the pins are, once for all that come together', () => {
  drawing.fire('style.load')
  const day = L.layerGroup([L.marker([41.01, 28.98]), L.marker([41.02, 28.97])]).addTo(map)
  L.polyline([
    [41.01, 28.98],
    [41.02, 28.97],
  ]).addTo(map)
  drawing.setData.mockClear()
  paint()
  expect(drawing.setData).toHaveBeenCalledOnce()
  expect(pins()).toEqual([
    [28.98, 41.01],
    [28.97, 41.02],
  ])
  // A line is no pin, so nothing changes for the names.
  L.polyline([
    [41.01, 28.98],
    [41.03, 28.99],
  ]).addTo(map)
  paint()
  expect(drawing.setData).toHaveBeenCalledOnce()
  day.remove()
  paint()
  expect(pins()).toEqual([])
})

it('tells it again when the browser took the drawing away for a while', () => {
  drawing.fire('style.load')
  drawing.fire('webglcontextlost')
  drawing.setGlobalStateProperty.mockClear()
  chooseLanguage('tr')
  L.marker([41.01, 28.98]).addTo(map)
  paint()
  expect(drawing.setGlobalStateProperty).not.toHaveBeenCalled()
  drawing.fire('style.load')
  expect(drawing.setGlobalStateProperty).toHaveBeenLastCalledWith('language', 'tr')
  expect(pins()).toEqual([[28.98, 41.01]])
})

it('stops when the drawing is removed', () => {
  drawing.fire('style.load')
  drawing.setGlobalStateProperty.mockClear()
  L.marker([41.01, 28.98]).addTo(map)
  drawing.fire('remove')
  chooseLanguage('tr')
  L.marker([41.02, 28.98]).addTo(map)
  paint()
  expect(drawing.setGlobalStateProperty).not.toHaveBeenCalled()
})
