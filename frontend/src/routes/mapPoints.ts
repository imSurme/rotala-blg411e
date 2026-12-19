/** The map data of a route's day and the tile address (WBS-8.2). */
import type { StoredRoute } from '@/api/savedRoutes'
import { placeName } from '@/i18n'

export type LatLon = [number, number]

/** What the map of one day shows. */
export interface MapPoints {
  /** The day's visits in visit order, numbered 1, 2, 3, ...; meal breaks have no place. */
  visits: { id: number; number: number; name: string; lat: number; lon: number }[]
  accommodation: { name: string | null; lat: number; lon: number } | null
  /** From the accommodation, when there is one, through the visits in order. */
  line: LatLon[]
}

/** The map data of day `dayNumber` of a stored route. Implements FR-56. */
export function dayPoints(route: StoredRoute, dayNumber: number): MapPoints {
  const day = route.route.days.find((d) => d.day_number === dayNumber)
  const visits: MapPoints['visits'] = []
  for (const stop of day?.stops ?? []) {
    const place = stop.place_id == null ? undefined : route.places[String(stop.place_id)]
    if (stop.kind !== 'visit' || !place || stop.place_id == null) continue
    visits.push({
      id: stop.place_id,
      number: visits.length + 1,
      name: placeName(place),
      lat: place.lat,
      lon: place.lon,
    })
  }
  const accommodation = route.trip.accommodation
  const line: LatLon[] = visits.map((visit) => [visit.lat, visit.lon])
  if (accommodation) line.unshift([accommodation.lat, accommodation.lon])
  return { visits, accommodation, line }
}

/** OpenStreetMap's tiles, used under its tile usage policy. */
export const OSM_TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'

/**
 * The tile address (NFR-29) from a setting: OpenStreetMap's when the setting is missing or blank,
 * another provider's otherwise. Tiles are only loaded for what the map shows; nothing is
 * prefetched.
 */
export function tileUrlFrom(setting: string | undefined): string {
  return setting?.trim() || OSM_TILES
}

export const TILE_URL = tileUrlFrom(import.meta.env.VITE_TILE_URL)
