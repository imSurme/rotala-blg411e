import L from 'leaflet'
import { atlas, type AtlasStop } from './atlas'
import { OSM_TILES, TILE_URL } from '@/routes/mapPoints'

/** FR-56, NFR-29. Respect configured raster providers and support non-canvas clients. */
export function basemap(map: L.Map, stops: AtlasStop[] = [], url = TILE_URL) {
  const vector =
    url === OSM_TILES && !import.meta.env.VITE_TILE_URL?.trim() && typeof Path2D !== 'undefined'
      ? atlas(map, stops)
      : undefined
  return { vector, layer: vector ?? L.tileLayer(url, { maxZoom: 19 }) }
}
