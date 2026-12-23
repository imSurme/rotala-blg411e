import { MaplibreGL } from '@maplibre/maplibre-gl-leaflet'
import type L from 'leaflet'
import { setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

import { mapStyle } from './mapStyle'

// MapLibre looks for its worker beside its own file, where a Vite build does not put it. The file is
// used as it is (`?url`): bundled again (`?worker`), it fails with "e is not defined".
setWorkerUrl(workerUrl)

/**
 * The map drawn in the browser from OpenFreeMap's data. It fires `ready` once the first view is
 * drawn and `failed` for each part that could not be loaded. In its own file, so MapLibre is
 * downloaded only when a map is opened. Implements FR-56 and NFR-29.
 */
const VectorLayer = MaplibreGL.extend({
  onAdd(this: L.MaplibreGL, map: L.Map) {
    MaplibreGL.prototype.onAdd.call(this, map)
    const drawing = this.getMaplibreMap()
    drawing.on('load', () => this.fire('ready'))
    drawing.on('error', () => this.fire('failed'))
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
  return new Layer({ style: mapStyle, interactive: false })
}
