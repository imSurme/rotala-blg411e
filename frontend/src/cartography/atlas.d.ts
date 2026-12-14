import type { GridLayer, Map, LatLngTuple } from 'leaflet'

export interface AtlasStop {
  n: string
  coords: LatLngTuple
}
export interface Atlas extends GridLayer {
  focus(index: number): void
  route(stops: AtlasStop[], trace?: boolean): void
}
/** FR-56, FR-57, NFR-29. Draw a Shortbread base map under Leaflet markers. */
export function atlas(map: Map, stops: AtlasStop[]): Atlas
