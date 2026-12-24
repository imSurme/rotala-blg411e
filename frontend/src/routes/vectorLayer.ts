import { MaplibreGL } from '@maplibre/maplibre-gl-leaflet'
import type L from 'leaflet'
import { setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

import { language } from '@/i18n'

import { keepNames } from './mapNames'
import { SIGN_SCALE, signImage } from './mapSigns'
import { mapStyle } from './mapStyle'

// MapLibre looks for its worker beside its own file, where a Vite build does not put it. The file is
// used as it is (`?url`): bundled again (`?worker`), it fails with "e is not defined".
setWorkerUrl(workerUrl)

/** As large as a pin (map.css). */
const PIN = 28

/**
 * The map drawn in the browser from OpenFreeMap's data. It fires `answer` when the server says
 * which parts there are, `part` for each part that has arrived and `failed` for each that could not
 * be loaded. Its names follow the language of the page and keep clear of the pins on the map. In its
 * own file, so MapLibre is downloaded only when a map is opened.
 * Implements FR-56, NFR-29 and NFR-31.
 */
const VectorLayer = MaplibreGL.extend({
  onAdd(this: L.MaplibreGL, map: L.Map) {
    MaplibreGL.prototype.onAdd.call(this, map)
    const drawing = this.getMaplibreMap()
    drawing.on('sourcedata', (e) => {
      if (e.sourceId !== 'map') return
      if (e.sourceDataType === 'metadata') this.fire('answer')
      if (!e.tile) return
      // MapLibre calls a part that the server does not have (404) loaded, but without an index.
      if (!e.tile.latestFeatureIndex) return void this.fire('failed')
      drawing.getContainer().classList.add('map-drawn')
      this.fire('part')
    })
    drawing.on('error', () => this.fire('failed'))
    // Each sign is drawn when the first name with it comes into view.
    drawing.setMissingStyleImageResolver((id) => {
      if (id === 'pin-place') {
        const empty = { width: PIN, height: PIN, data: new Uint8Array(PIN * PIN * 4) }
        return void drawing.addImage(id, empty)
      }
      try {
        const sign = signImage(id)
        if (sign) drawing.addImage(id, sign, { pixelRatio: SIGN_SCALE })
      } catch {
        // The names come without their signs; an error here would count as a failed part of the map.
      }
    })
    keepNames(map, drawing)
    return this
  },
  onRemove(this: L.MaplibreGL, map: L.Map) {
    // Without a drawing (WebGL refused it) there is only the empty container to take away.
    if (this.getMaplibreMap()) MaplibreGL.prototype.onRemove.call(this, map)
    else this.getContainer()?.remove()
    return this
  },
})

export function vectorLayer(): L.Layer {
  // Leaflet's `extend` loses the constructor's type.
  const Layer = VectorLayer as unknown as new (options: L.LeafletMaplibreGLOptions) => L.Layer
  return new Layer({ style: mapStyle, interactive: false, globalState: { language: language() } })
}
