import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'

import { TILE_URL, type LatLon, type MapPoints } from './mapPoints'

const ISTANBUL: LatLon = [41.0082, 28.9784]

/** The names Leaflet fills in a tile address for each tile, besides the layer's own options. */
const TILE_FIELDS = { s: 'a', x: 0, y: 0, '-y': 0, z: 0, r: '' }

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
 * credit linked to its copyright page. The markers only name their stop on hover, so they are
 * kept out of the tab order. When no tile can be loaded, or the map cannot be set up at all, the
 * map says so and the list and the credit stay usable; a single lost tile hides nothing. The zoom
 * buttons behind that notice cannot be focused.
 * Implements FR-56, FR-57, NFR-20, NFR-29 and UC-04 A2.
 */
export function RouteMap({ points, label, tileUrl = TILE_URL }: RouteMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const [unavailable, setUnavailable] = useState(false)

  useEffect(() => {
    if (!container.current) return
    let map: L.Map | undefined
    try {
      const tiles = L.tileLayer(tileUrl, { maxZoom: 19 })
      // An unknown name in the address throws here, before the map exists: an error halfway
      // through the setup leaves a map that Leaflet cannot remove.
      // `extend` also copies the options' defaults, which a spread leaves out.
      L.Util.template(tileUrl, L.Util.extend({ ...TILE_FIELDS }, tiles.options))
      map = L.map(container.current, { attributionControl: false, scrollWheelZoom: false })
      let tileLoaded = false
      tiles
        .on('tileload', () => {
          tileLoaded = true
          setUnavailable(false)
        })
        .on('tileerror', () => {
          if (!tileLoaded) setUnavailable(true)
        })
        .addTo(map)

      const { accommodation, visits, line } = points
      if (accommodation) {
        L.marker([accommodation.lat, accommodation.lon], {
          title: accommodation.name ?? 'Your accommodation',
          icon: pin('map-pin map-pin-home', 'H'),
          keyboard: false,
        }).addTo(map)
      }
      for (const visit of visits) {
        L.marker([visit.lat, visit.lon], {
          title: `${visit.number}. ${visit.name}`,
          icon: pin('map-pin', String(visit.number)),
          keyboard: false,
        }).addTo(map)
      }
      if (line.length > 1) L.polyline(line, { color: '#2349b8', weight: 3 }).addTo(map)

      if (line.length > 0) map.fitBounds(L.latLngBounds(line), { padding: [28, 28], maxZoom: 16 })
      else map.setView(ISTANBUL, 13)
    } catch {
      // E.g. a tile address with an unknown placeholder: the failure stays inside the map.
      setUnavailable(true)
    }
    return () => {
      try {
        map?.remove()
      } catch {
        // E.g. a map whose setup failed halfway: the page must not fail with it.
      }
    }
  }, [points, tileUrl])

  return (
    <section className="route-map" aria-label={label}>
      <div ref={container} className="route-map-canvas" inert={unavailable} />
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
