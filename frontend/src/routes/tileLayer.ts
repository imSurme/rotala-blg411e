import L from 'leaflet'

import { TILE_URL } from './mapPoints'

/** The names Leaflet fills in a tile address for each tile, besides the layer's own options. */
const TILE_FIELDS = { s: 'a', x: 0, y: 0, '-y': 0, z: 0, r: '' }

/**
 * The raster tiles of both maps. An unknown name in the address throws here, before a map exists:
 * an error halfway through the setup leaves a map that Leaflet cannot remove. `extend` also copies
 * the options' defaults, which a spread leaves out. Implements FR-56 and NFR-29.
 */
export function tileLayer(url = TILE_URL): L.TileLayer {
  const tiles = L.tileLayer(url, { maxZoom: 19 })
  L.Util.template(url, L.Util.extend({ ...TILE_FIELDS }, tiles.options))
  return tiles
}
