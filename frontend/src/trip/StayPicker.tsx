import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { basemap } from '@/cartography/basemap'
import type { Accommodation } from './types'

/** FR-18, FR-57. The center is keyboard-selectable after panning with the arrow keys. */
export default function StayPicker({
  value,
  choose,
}: {
  value?: Accommodation
  choose: (a: Accommodation) => void
}) {
  const node = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const [offline, setOffline] = useState(false)
  useEffect(() => {
    if (!node.current) return
    const m = L.map(node.current, { scrollWheelZoom: false, attributionControl: false })
    map.current = m
    m.setView(value ? [value.lat, value.lon] : [41.018, 28.978], value ? 16 : 12)
    let loaded = false
    try {
      basemap(m)
        .layer.on('tileerror', () => {
          if (!loaded) setOffline(true)
        })
        .on('tileload', () => {
          loaded = true
          setOffline(false)
        })
        .addTo(m)
    } catch {
      setOffline(true)
    }
    m.on('click', (e) => m.panTo(e.latlng, { animate: false }))
    return () => {
      m.remove()
      map.current = null
    }
  }, [value])
  return (
    <div className="stay-map">
      <p className="hint">
        Click the map or use the arrow keys to move your stay under the pin. Zoom with + and −.
      </p>
      <div className="picker-frame">
        <div ref={node} className="picker" role="region" aria-label="Accommodation map" />
        <span aria-hidden="true" className="center-pin">
          H
        </span>
      </div>
      <p className="hint">
        ©{' '}
        <a target="_blank" rel="noreferrer" href="https://www.openstreetmap.org/copyright">
          OpenStreetMap
        </a>{' '}
        contributors
      </p>
      {offline && <p role="alert">Map unavailable. Try again or continue without a stay.</p>}
      <button
        type="button"
        className="chip-button chip-primary"
        disabled={offline}
        onClick={() => {
          const point = map.current?.getCenter()
          if (point) choose({ ...value, lat: point.lat, lon: point.lng })
        }}
      >
        Use map center
      </button>
    </div>
  )
}
