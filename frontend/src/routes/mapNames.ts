/** The names on the drawn map: in the language of the page and clear of the pins (WBS-8.2). */
import L from 'leaflet'
import type { GeoJSONSource, Map as Drawing } from 'maplibre-gl'

import { language, onLanguage } from '@/i18n'

function pinPlaces(map: L.Map): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const features: GeoJSON.Feature<GeoJSON.Point>[] = []
  map.eachLayer((layer) => {
    if (!(layer instanceof L.Marker)) return
    const { lat, lng } = layer.getLatLng()
    features.push({
      type: 'Feature',
      properties: {},
      geometry: { type: 'Point', coordinates: [lng, lat] },
    })
  })
  return { type: 'FeatureCollection', features }
}

/**
 * Tells `drawing` the language of the page and where the pins on `map` are, now and whenever one of
 * them changes, until the drawing is removed. The style does the rest (mapStyle.ts).
 * Implements FR-56 and NFR-31.
 */
export function keepNames(map: L.Map, drawing: Drawing) {
  let ready = false
  let due = 0
  let known = ''
  const update = () => {
    due = 0
    if (!ready) return
    drawing.setGlobalStateProperty('language', language())
    const pins = pinPlaces(map)
    if (JSON.stringify(pins) === known) return
    known = JSON.stringify(pins)
    void drawing.getSource<GeoJSONSource>('pins')?.setData(pins)
  }
  // Once for all the pins and paths of a day, which come one after the other.
  const soon = () => {
    due ||= requestAnimationFrame(update)
  }
  // Again when the browser gives the drawing back, e.g. on a phone after another app: it then
  // starts with the first language.
  drawing.on('style.load', () => {
    ready = true
    update()
  })
  drawing.on('webglcontextlost', () => {
    ready = false
  })
  map.on('layeradd layerremove', soon)
  const stop = onLanguage(soon)
  drawing.once('remove', () => {
    cancelAnimationFrame(due)
    map.off('layeradd layerremove', soon)
    stop()
  })
}
