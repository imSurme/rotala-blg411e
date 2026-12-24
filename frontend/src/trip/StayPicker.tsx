import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MAP_LIMITS, TILE_URL, wheelWhileFocused } from '@/routes/mapPoints'
import { tileLayer } from '@/routes/tileLayer'
import { useTexts } from '@/i18n'
import { canMove } from '@/motion/motion'
import type { Accommodation } from './types'

/**
 * The accommodation picker. The map follows the chosen point only, so typing the stay's name
 * keeps the map, its zoom and its tiles. A map that cannot be set up or removed stays inside the
 * picker, and the trip can be planned without a stay. The page scrolls to it when it opens.
 * FR-18, FR-57, NFR-29. The center is keyboard-selectable after panning with the arrow keys.
 */
export default function StayPicker({
  value,
  choose,
}: {
  value?: Accommodation
  choose: (a: Accommodation) => void
}) {
  const t = useTexts()
  const root = useRef<HTMLDivElement>(null)
  const node = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const [offline, setOffline] = useState(false)
  const lat = value?.lat
  const lon = value?.lon
  useEffect(() => {
    root.current?.scrollIntoView?.({
      block: 'nearest',
      behavior: canMove() ? 'smooth' : 'instant',
    })
  }, [])
  useEffect(() => {
    if (!node.current) return
    let m: L.Map | undefined
    setOffline(false)
    try {
      const tiles = tileLayer()
      // The wheel keeps the pin's point.
      m = L.map(node.current, {
        ...MAP_LIMITS,
        scrollWheelZoom: 'center',
        attributionControl: false,
      })
      const created = m
      wheelWhileFocused(created)
      const chosen = lat !== undefined && lon !== undefined
      created.setView(chosen ? [lat, lon] : [41.018, 28.978], chosen ? 16 : 12)
      let loaded = false
      tiles
        .on('tileerror', () => {
          if (!loaded) setOffline(true)
        })
        .on('tileload', () => {
          loaded = true
          setOffline(false)
        })
        .addTo(created)
      created.on('click', (e) => created.panTo(e.latlng, { animate: false }))
      map.current = created
    } catch {
      setOffline(true)
    }
    return () => {
      map.current = null
      try {
        m?.remove()
      } catch {
        // A partially initialized map must not take the trip form down with it.
      }
    }
  }, [lat, lon])
  return (
    <div className="stay-map" ref={root}>
      <p className="hint">{t.stay.help}</p>
      <div className="picker-frame">
        <div ref={node} className="picker" role="region" aria-label={t.stay.map} />
        <span aria-hidden="true" className="center-pin">
          H
        </span>
      </div>
      <p className="hint">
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
      {offline && <p role="alert">{t.stay.offline}</p>}
      <button
        type="button"
        className="chip-button chip-primary"
        disabled={offline}
        onClick={() => {
          const point = map.current?.getCenter()
          if (point) choose({ ...value, lat: point.lat, lon: point.lng })
        }}
      >
        {t.stay.use}
      </button>
    </div>
  )
}
