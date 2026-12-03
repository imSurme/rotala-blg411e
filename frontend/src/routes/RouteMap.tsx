import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'

import { TILE_URL, type LatLon, type MapPoints } from './mapPoints'

const ISTANBUL: LatLon = [41.0082, 28.9784]

const pin = (className: string, text: string) =>
  L.divIcon({
    className: '',
    html: `<span class="${className}">${text}</span>`,
    iconSize: [28, 28],
  })

interface RouteMapProps {
  points: MapPoints
  /** The accessible name of the map, e.g. "Map of day 1". */
  label: string
  tileUrl?: string
}

/**
 * The map of one day (WBS-8.2): numbered markers for the visits in visit order joined by a line,
 * a separate marker for the accommodation, no marker for meal breaks, and the OpenStreetMap
 * credit linked to its copyright page. When the tiles cannot be loaded, the map says so and the
 * list stays usable. Implements FR-56, FR-57, NFR-29 and UC-04 A2.
 */
export function RouteMap({ points, label, tileUrl = TILE_URL }: RouteMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const [unavailable, setUnavailable] = useState(false)

  useEffect(() => {
    if (!container.current) return
    const map = L.map(container.current, { attributionControl: false, scrollWheelZoom: false })
    L.tileLayer(tileUrl, { maxZoom: 19 })
      .on('tileerror', () => setUnavailable(true))
      .addTo(map)

    const { accommodation, visits, line } = points
    if (accommodation) {
      L.marker([accommodation.lat, accommodation.lon], {
        title: accommodation.name ?? 'Your accommodation',
        icon: pin('map-pin map-pin-home', 'H'),
      }).addTo(map)
    }
    for (const visit of visits) {
      L.marker([visit.lat, visit.lon], {
        title: `${visit.number}. ${visit.name}`,
        icon: pin('map-pin', String(visit.number)),
      }).addTo(map)
    }
    if (line.length > 1) L.polyline(line, { color: '#2349b8', weight: 3 }).addTo(map)

    if (line.length > 0) map.fitBounds(L.latLngBounds(line), { padding: [28, 28], maxZoom: 16 })
    else map.setView(ISTANBUL, 13)
    return () => {
      map.remove()
    }
  }, [points, tileUrl])

  return (
    <section className="route-map" aria-label={label}>
      <div ref={container} className="route-map-canvas" />
      {unavailable && (
        <p role="status" className="map-unavailable">
          The map is not available right now.
        </p>
      )}
      <p className="map-credit">
        ©{' '}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
          OpenStreetMap
        </a>{' '}
        contributors
      </p>
    </section>
  )
}
