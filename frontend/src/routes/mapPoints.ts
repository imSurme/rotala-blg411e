/** The map data of a route's day and the tile address (WBS-8.2, CR-16). */
import type L from 'leaflet'

import type { StoredRoute } from '@/api/savedRoutes'
import { placeName } from '@/i18n'

export type LatLon = [number, number]

/** What the map of one day shows. */
export interface MapPoints {
  /** The day's visits in visit order, numbered 1, 2, 3, ...; meals and accommodation have no number. */
  visits: { id: number; number: number; name: string; lat: number; lon: number }[]
  accommodation: { name: string | null; lat: number; lon: number } | null
  /** From the accommodation, when there is one, through the visits and any accommodation returns. */
  line: LatLon[]
}

/** The map data of day `dayNumber` of a stored route. Implements FR-56 and CR-16. */
export function dayPoints(route: StoredRoute, dayNumber: number): MapPoints {
  const day = route.route.days.find((d) => d.day_number === dayNumber)
  const accommodation = route.trip.accommodation
  const visits: MapPoints['visits'] = []
  const line: LatLon[] = accommodation ? [[accommodation.lat, accommodation.lon]] : []
  for (const stop of day?.stops ?? []) {
    if (stop.kind === 'accommodation' && accommodation) {
      line.push([accommodation.lat, accommodation.lon])
      continue
    }
    const place = stop.place_id == null ? undefined : route.places[String(stop.place_id)]
    if (stop.kind !== 'visit' || !place || stop.place_id == null) continue
    visits.push({
      id: stop.place_id,
      number: visits.length + 1,
      name: placeName(place),
      lat: place.lat,
      lon: place.lon,
    })
    line.push([place.lat, place.lon])
  }
  return { visits, accommodation, line }
}

/**
 * How far the maps go: from the whole region to a single building. At the first zoom the bounds are
 * wider than a large screen; in a frame larger than they are, a dragged map springs back.
 */
export const MAP_LIMITS: L.MapOptions = {
  minZoom: 8,
  maxZoom: 19,
  maxBounds: [
    [38, 23.5],
    [44, 34.5],
  ],
  maxBoundsViscosity: 1,
}

/**
 * For a map in the middle of a page: the wheel zooms it only while it has the focus. Before a click
 * on it, the page scrolls past it.
 */
export function wheelWhileFocused(map: L.Map) {
  map.scrollWheelZoom.disable()
  map.on('focus', () => map.scrollWheelZoom.enable())
  map.on('blur', () => map.scrollWheelZoom.disable())
}

/** OpenStreetMap's tiles, used under its tile usage policy when the default map cannot be drawn. */
export const OSM_TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'

/**
 * The tile address (NFR-29) from a setting: undefined when it is missing or blank, which means the
 * default map (tileLayer.ts); another provider's otherwise. Tiles are only loaded for what the map shows; nothing is
 * prefetched.
 */
export function tileUrlFrom(setting: string | undefined): string | undefined {
  return setting?.trim() || undefined
}

export const TILE_URL = tileUrlFrom(import.meta.env.VITE_TILE_URL)
