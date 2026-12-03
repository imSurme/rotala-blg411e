/** The map data of a route's day and the tile address (WBS-8.2). */
import type { StoredRoute } from '@/api/savedRoutes'

export type LatLon = [number, number]

/** What the map of one day shows. */
export interface MapPoints {
  /** The day's visits in visit order, numbered 1, 2, 3, ...; meal breaks have no place. */
  visits: { number: number; name: string; lat: number; lon: number }[]
  accommodation: { name: string | null; lat: number; lon: number } | null
  /** From the accommodation, when there is one, through the visits in order. */
  line: LatLon[]
}

/** The map data of day `dayNumber` of a stored route. Implements FR-56. */
export function dayPoints(route: StoredRoute, dayNumber: number): MapPoints {
  const day = route.route.days.find((d) => d.day_number === dayNumber)
  const visits: MapPoints['visits'] = []
  for (const stop of day?.stops ?? []) {
    const place = stop.place_id === null ? undefined : route.places[String(stop.place_id)]
    if (stop.kind !== 'visit' || !place) continue
    visits.push({
      number: visits.length + 1,
      name: place.name_en ?? place.name,
      lat: place.lat,
      lon: place.lon,
    })
  }
  const accommodation = route.trip.accommodation
  const line: LatLon[] = visits.map((visit) => [visit.lat, visit.lon])
  if (accommodation) line.unshift([accommodation.lat, accommodation.lon])
  return { visits, accommodation, line }
}

/**
 * The tile address (NFR-29): OpenStreetMap's by default, another provider through `VITE_TILE_URL`.
 * Tiles are only loaded for what the map shows; nothing is prefetched.
 */
export const TILE_URL =
  import.meta.env.VITE_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
