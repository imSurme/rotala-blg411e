import L from 'leaflet'

import { OSM_TILES, TILE_URL } from './mapPoints'

/** The names Leaflet fills in a tile address for each tile, besides the layer's own options. */
const TILE_FIELDS = { s: 'a', x: 0, y: 0, '-y': 0, z: 0, r: '' }

/** How long OpenFreeMap may take to draw the first view before OpenStreetMap's tiles replace it. */
const PATIENCE = 8000

/**
 * An unknown name in the address throws here, before a map exists: an error halfway through the
 * setup leaves a map that Leaflet cannot remove. `extend` also copies the options' defaults, which
 * a spread leaves out.
 */
function pictureTiles(url: string): L.TileLayer {
  const tiles = L.tileLayer(url, { maxZoom: 19 })
  L.Util.template(url, L.Util.extend({ ...TILE_FIELDS }, tiles.options))
  return tiles
}

function hasWebGL(): boolean {
  try {
    const context = document.createElement('canvas').getContext('webgl2')
    context?.getExtension('WEBGL_lose_context')?.loseContext()
    return !!context
  } catch {
    return false
  }
}

/**
 * The layer behind the pins of both maps. By default OpenFreeMap's map in our own calm style; when
 * the browser cannot draw it, or it fails or stays silent before the first view, OpenStreetMap's
 * tiles take its place. A tile address in the setting replaces both. Whatever is shown, the layer
 * fires `tileload` and `tileerror` as Leaflet's tiles do. Implements FR-56, NFR-04 and NFR-29.
 */
export function tileLayer(url = TILE_URL): L.Layer {
  if (url) return pictureTiles(url)
  if (!hasWebGL()) return pictureTiles(OSM_TILES)

  const group = L.layerGroup()
  let settled = false
  let timer: number | undefined
  let drawn: L.Layer | undefined
  const fallBack = () => {
    if (settled) return
    settled = true
    clearTimeout(timer)
    if (drawn) group.removeLayer(drawn)
    const tiles = pictureTiles(OSM_TILES)
    tiles.on('tileload tileerror', (e) => group.fire(e.type))
    group.addLayer(tiles)
  }
  // A page in the background draws nothing, so its waiting time does not count.
  const wait = () => {
    timer = window.setTimeout(() => (document.hidden ? wait() : fallBack()), PATIENCE)
  }
  group.once('add', () => {
    wait()
    import('./vectorLayer')
      .then(({ vectorLayer }) => {
        if (settled) return
        drawn = vectorLayer()
        drawn.on('failed', fallBack).on('ready', () => {
          if (settled) return
          settled = true
          clearTimeout(timer)
          group.fire('tileload')
        })
        group.addLayer(drawn)
      })
      .catch(fallBack)
  })
  group.once('remove', () => {
    settled = true
    clearTimeout(timer)
  })
  return group
}
