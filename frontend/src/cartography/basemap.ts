import L from 'leaflet'
import { atlas, type AtlasStop } from './atlas'
import { OSM_TILES, TILE_URL } from '@/routes/mapPoints'

/** FR-56, NFR-29. Validate raster templates before Leaflet starts building the map. */
export function prepareRaster(url = TILE_URL) {
  if (url === OSM_TILES && !import.meta.env.VITE_TILE_URL?.trim() && typeof Path2D !== 'undefined')
    return null
  const tiles = L.tileLayer(url, { maxZoom: 19 })
  const fields = { s: 'a', x: 0, y: 0, '-y': 0, z: 0, r: '' }
  // Leaflet supports inherited options as well as per-tile fields.
  L.Util.template(url, L.Util.extend(fields, tiles.options))
  return tiles
}

/** FR-56, NFR-29. Respect configured raster providers and support non-canvas clients. */
export function basemap(map: L.Map, stops: AtlasStop[] = [], raster = prepareRaster()) {
  if (raster) return { vector: undefined, layer: raster }
  const vector = atlas(map, stops)
  return { vector, layer: vector }
}
