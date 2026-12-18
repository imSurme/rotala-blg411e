/** The texts and map paths of public transport suggestions (FR-69, R17 #177). */
import type { Direction } from 'leaflet'

import type { RouteTransit, TransitLeg, TransitLine, TransitSuggestion } from '@/api/transit'
import { texts } from '@/i18n'

import type { LatLon } from './mapPoints'

/** A ride's path on the map; `color` null means the default transit colour. */
export interface TransitPath {
  color: string | null
  points: LatLon[]
}

function ride(line: TransitLine): string {
  const t = texts().transit
  const vehicle = line.vehicle ? t.vehicles[line.vehicle] : undefined
  const name = line.name ?? vehicle ?? t.line
  const stops = line.from_stop && line.to_stop ? ` ${line.from_stop} → ${line.to_stop}` : ''
  const count = line.stop_count != null ? ', ' + t.stops(line.stop_count) : ''
  return name + stops + count
}

/** A ride's badge: its line's name, or its vehicle ("Ferry"). */
export function badgeName(line: TransitLine): string {
  const t = texts().transit
  return line.name ?? (line.vehicle ? t.vehicles[line.vehicle] : undefined) ?? t.line
}

/** The short form for a list row: "Gülhane → Kadıköy" and "~41 min · 4 stops". */
export function suggestionParts(suggestion: TransitSuggestion): { stops: string; meta: string } {
  const t = texts()
  const first = suggestion.lines[0]
  const last = suggestion.lines.at(-1)
  const stops = first?.from_stop && last?.to_stop ? `${first.from_stop} → ${last.to_stop}` : ''
  const counts = suggestion.lines.map((line) => line.stop_count)
  const count = counts.every((n) => n != null)
    ? ' · ' + t.transit.stops(counts.reduce<number>((sum, n) => sum + (n ?? 0), 0))
    : ''
  return { stops, meta: '~' + t.common.minutes(suggestion.minutes) + count }
}

/** "Public transport ~26 min: T1 Gülhane → Karaköy, 3 stops". */
export function suggestionText(suggestion: TransitSuggestion): string {
  const t = texts()
  const rides = suggestion.lines.map(ride).join(t.transit.then)
  return t.transit.suggestion('~' + t.common.minutes(suggestion.minutes), rides)
}

/** The short notice of a leg without a suggestion. */
export function legNotice(status: Exclude<TransitLeg['status'], 'suggested'>): string {
  return texts().transit.notices[status]
}

/** What the map draws for one leg: the walks to and from the stops and the rides. */
export interface LegPaths {
  rides: TransitPath[]
  walks: LatLon[][]
}

/**
 * The suggestion of the leg that arrives at the visit at `position` of day `dayNumber`, for the
 * map; undefined when that leg has none (the first visit of a day has no leg).
 */
export function legPaths(
  transit: RouteTransit | undefined,
  dayNumber: number,
  position: number,
): LegPaths | undefined {
  const leg = transit?.legs.find((l) => l.day_number === dayNumber && l.to_position === position)
  if (!leg?.suggestion) return undefined
  const rides = leg.suggestion.lines
    .filter((line) => line.path.length > 1)
    .map((line) => ({ color: line.color, points: line.path as LatLon[] }))
  const walks = (leg.suggestion.walks ?? []).filter((walk) => walk.length > 1) as LatLon[][]
  return { rides, walks }
}

type Size = { x: number; y: number }

/**
 * Where the small window opens around the pointer, so it stays inside the map: above when there
 * is room, else below; beside the path near the left or right edge.
 */
export function tipDirection(point: Size, card: Size, map: Size): Direction {
  const margin = 16
  if (point.x < card.x / 2 + margin) return 'right'
  if (point.x > map.x - card.x / 2 - margin) return 'left'
  return point.y < card.y + margin ? 'bottom' : 'top'
}

/** The colour of a line without one in the transit source. */
export const DEFAULT_LINE_COLOR = '#8a3fb0'
const DARK_TEXT = '#000000'
/**
 * Up to this luminance white text keeps 4.5:1 ((1 + 0.05) / (0.18 + 0.05) ≈ 4.57); above it
 * black text does ((0.18 + 0.05) / 0.05 = 4.6). NFR-20; #219 review (Celil 10, Hikmet 2).
 */
const WHITE_TEXT_UP_TO = 0.18
/** A path at most this light keeps 3:1 against the white casing and the light map. */
const PATH_UP_TO = 0.3

/** The relative luminance of a `#rrggbb` colour (WCAG), 0 for black to 1 for white. */
export function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/**
 * A line's colours for its badge and its path: white text on a dark line, black text on a light
 * one (at least 4.5:1 either way), and for a light line a darker shade of the same colour as its
 * path (at least 3:1 on the map).
 */
export function lineColors(color: string | null): { badge: string; text: string; path: string } {
  const badge = color && /^#[0-9a-f]{6}$/i.test(color) ? color.toLowerCase() : DEFAULT_LINE_COLOR
  const text = luminance(badge) <= WHITE_TEXT_UP_TO ? '#ffffff' : DARK_TEXT
  let path = badge
  for (let k = 0.95; luminance(path) > PATH_UP_TO && k > 0; k -= 0.05) {
    path =
      '#' +
      [1, 3, 5]
        .map((i) =>
          Math.round(parseInt(badge.slice(i, i + 2), 16) * k)
            .toString(16)
            .padStart(2, '0'),
        )
        .join('')
  }
  return { badge, text, path }
}

/** Google Maps' public transport directions for a leg, for step-by-step help on the day. */
export function mapsUrl(from: LatLon, to: LatLon): string {
  const query = new URLSearchParams({
    api: '1',
    origin: from.join(','),
    destination: to.join(','),
    travelmode: 'transit',
  })
  return 'https://www.google.com/maps/dir/?' + query.toString()
}
