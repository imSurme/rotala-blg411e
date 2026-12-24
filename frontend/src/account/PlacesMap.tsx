import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'

import type { MyPlace } from '@/api/accountData'
import { placeName, useLanguage, useTexts } from '@/i18n'
import { MAP_LIMITS, TILE_URL, wheelWhileFocused } from '@/routes/mapPoints'
import { tileLayer } from '@/routes/tileLayer'

/**
 * Every place as a dot with its name on hover. The dots are not reachable by keyboard: the list
 * under the map names the same places (NFR-20). A map that cannot be set up, or gets no tiles,
 * says so and leaves the list. Implements FR-72 and NFR-29.
 */
export default function PlacesMap({ places }: { places: MyPlace[] }) {
  const t = useTexts()
  const language = useLanguage()
  const node = useRef<HTMLDivElement>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    if (!node.current || !places.length) return
    let map: L.Map | undefined
    try {
      const tiles = tileLayer()
      map = L.map(node.current, { ...MAP_LIMITS, attributionControl: false })
      wheelWhileFocused(map)
      let loaded = false
      tiles
        .on('tileerror', () => {
          if (!loaded) setOffline(true)
        })
        .on('tileload', () => {
          loaded = true
          setOffline(false)
        })
      map.fitBounds(L.latLngBounds(places.map((p) => [p.lat, p.lon])), {
        padding: [30, 30],
        maxZoom: 15,
      })
      tiles.addTo(map)
      for (const place of places) {
        // As a node, so a name is never read as HTML.
        const name = document.createElement('span')
        name.textContent = placeName(place)
        L.circleMarker([place.lat, place.lon], {
          radius: 7,
          color: '#ffffff',
          weight: 2,
          fillColor: '#2349b8',
          fillOpacity: 1,
        })
          .bindTooltip(name)
          .addTo(map)
      }
    } catch {
      setOffline(true)
    }
    return () => {
      try {
        map?.remove()
      } catch {
        // A partially initialized map must not take the account page down with it.
      }
    }
  }, [places, language])

  return (
    <div>
      <div ref={node} className="places-map" role="region" aria-label={t.account.places.map} />
      <p className="hint">
        {/* OpenFreeMap's credit, for when no tile address is set (CR-18). */}
        {!TILE_URL && (
          <>
            ©{' '}
            <a target="_blank" rel="noreferrer" href="https://openmaptiles.org/">
              OpenMapTiles
            </a>{' '}
          </>
        )}
        ©{' '}
        <a target="_blank" rel="noreferrer" href="https://www.openstreetmap.org/copyright">
          OpenStreetMap
        </a>
        {t.common.osmAfter}
      </p>
      {offline && <p role="alert">{t.account.places.offline}</p>}
    </div>
  )
}
