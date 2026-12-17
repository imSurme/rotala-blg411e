import { traceRoute } from '@/motion/traceRoute'
import { GlassButton } from '@/components/ui/glass'
import { PlusIcon, MinusIcon } from '@phosphor-icons/react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import { texts, useLanguage, useTexts } from '@/i18n'
import { tileLayer } from './tileLayer'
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
  children?: ReactNode
  onSelect?: (id: number) => void
  updates?: ReadonlyMap<number, unknown>
  selected?: number
}

/**
 * The map of one day (WBS-8.2): numbered markers for the visits in visit order joined by a line,
 * a separate marker for the accommodation, no marker for meal breaks, and the OpenStreetMap
 * credit linked to its copyright page. Interactive markers share the timeline selection.
 * If setup fails or no tiles load, the controls are inert and the list and credit stay usable.
 * Implements FR-56, FR-57, NFR-20, NFR-29 and UC-04 A2.
 */
export function RouteMap({
  points,
  label,
  tileUrl = TILE_URL,
  children,
  onSelect,
  updates,
  selected = -1,
}: RouteMapProps) {
  const t = useTexts()
  const language = useLanguage()
  const container = useRef<HTMLDivElement>(null)
  const [unavailable, setUnavailable] = useState(false)

  const draw = useRef<((points: MapPoints, select: RouteMapProps['onSelect']) => void) | undefined>(
    undefined,
  )
  const highlight = useRef<(index: number, changes: RouteMapProps['updates']) => void>(undefined)
  const zoom = useRef<((delta: number) => void) | undefined>(undefined)
  const reset = useRef<() => void>(undefined)
  useEffect(() => {
    let observer: ResizeObserver | undefined
    const scope = container.current?.closest('#day-panel')
    let afterSheet: (() => void) | undefined
    if (!container.current) return
    let map: L.Map | undefined
    try {
      const tiles = tileLayer(tileUrl)
      const m = (map = L.map(container.current, {
        attributionControl: false,
        scrollWheelZoom: false,
        zoomControl: false,
        zoomSnap: 0.25,
      }))
      zoom.current = (delta) => {
        m.setZoom(m.getZoom() + delta)
      }
      L.control.scale({ imperial: false }).addTo(m)
      const overlays = L.layerGroup().addTo(m)
      let line: LatLon[] = []
      let previous: MapPoints | undefined
      let lastSelect: RouteMapProps['onSelect']
      let lastTexts: ReturnType<typeof texts> | undefined
      const markers: L.Marker[] = []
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

      const fit = () => {
        if (!m.getContainer().offsetWidth && m.getZoom() !== undefined) return
        m.invalidateSize({ animate: false })
        if (line.length)
          m.fitBounds(L.latLngBounds(line), {
            paddingTopLeft: [45, 40],
            paddingBottomRight: [55, Math.min(128, m.getSize().y * 0.35)],
            maxZoom: 16,
            animate: false,
          })
        else m.setView(ISTANBUL, 13)
      }
      reset.current = fit
      // The tile layer outlives individual edits. Keep the user's framing
      // when the same places are reordered, and skip geometry work for timing edits.
      draw.current = (next, select) => {
        const { accommodation, visits } = next
        const t = texts()
        if (
          lastSelect === select &&
          lastTexts === t &&
          (previous === next || JSON.stringify(previous) === JSON.stringify(next))
        )
          return
        const trace = !!previous && JSON.stringify(line) !== JSON.stringify(next.line)
        // Keep the camera steady while a shorter route is drawn inside the current view.
        const refit =
          !previous ||
          !line.length ||
          !next.line.length ||
          (!L.latLngBounds(line).equals(L.latLngBounds(next.line)) &&
            !m.getBounds().contains(L.latLngBounds(next.line)))
        line = next.line
        previous = next
        lastSelect = select
        lastTexts = t
        if (refit) fit()
        overlays.clearLayers()
        markers.length = 0
        if (accommodation) {
          L.marker([accommodation.lat, accommodation.lon], {
            title: accommodation.name ?? t.map.stay,
            icon: pin('map-pin map-pin-home', 'H'),
            keyboard: false,
            interactive: false,
          }).addTo(overlays)
        }
        for (const visit of visits) {
          const marker = L.marker([visit.lat, visit.lon], {
            title: `${visit.number}. ${visit.name}`,
            icon: pin('map-pin', String(visit.number)),
            keyboard: !!select,
          }).addTo(overlays)
          markers.push(marker)
          if (select) {
            marker.on('click', () => select(visit.id))
            const node = marker.getElement()
            node?.setAttribute('aria-label', t.map.select(visit.number, visit.name))
            node?.addEventListener('keydown', (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                select(visit.id)
              }
            })
          }
        }
        if (line.length > 1) {
          const path = L.polyline(line, { color: '#2349b8', weight: 4 }).addTo(overlays)
          if (trace) traceRoute(path)
        }
      }
      if (typeof ResizeObserver !== 'undefined') {
        afterSheet = fit
        scope?.addEventListener('sheetsettled', fit)
        observer = new ResizeObserver(() => {
          if (!scope?.hasAttribute('data-moving')) fit()
        })
        observer.observe(container.current)
      }
      highlight.current = (index, changes) => {
        if (!previous) return
        const { visits } = previous
        markers.forEach((marker, i) => {
          const node = marker.getElement()
          node?.classList.toggle('chosen', index === i)
          node
            ?.querySelector('.map-pin')
            ?.classList.toggle('is-updated', !!changes?.has(visits[i].id))
          marker.setZIndexOffset(index === i ? 1000 : 0)
          if (lastSelect) node?.setAttribute('aria-pressed', String(index === i))
        })
        if (markers[index])
          m.panInside(markers[index].getLatLng(), {
            paddingTopLeft: [32, 32],
            paddingBottomRight: [45, Math.min(112, m.getSize().y * 0.35)],
            animate: false,
          })
      }
    } catch {
      // E.g. a tile address with an unknown placeholder: the failure stays inside the map.
      setUnavailable(true)
    }
    return () => {
      if (afterSheet) scope?.removeEventListener('sheetsettled', afterSheet)
      observer?.disconnect()
      draw.current = undefined
      highlight.current = undefined
      zoom.current = undefined
      reset.current = undefined
      try {
        map?.remove()
      } catch {
        // A partially initialized map must not break navigation away from the route.
      }
    }
  }, [tileUrl])
  useEffect(() => {
    try {
      draw.current?.(points, onSelect)
      highlight.current?.(selected, updates)
    } catch {
      setUnavailable(true)
    }
  }, [points, tileUrl, onSelect, selected, updates, language])

  return (
    <section className="route-map" aria-label={label}>
      <div className="route-map-canvas" inert={unavailable}>
        <div ref={container} className="route-map-layer" />
        <GlassButton tint={0.93} className="fit-map" onClick={() => reset.current?.()}>
          {t.map.fit}
        </GlassButton>
        <div className="map-tools">
          <GlassButton
            tint={0.93}
            aria-label={t.map.zoomIn}
            icon={<PlusIcon weight="bold" />}
            onClick={() => zoom.current?.(1)}
          />
          <GlassButton
            tint={0.93}
            aria-label={t.map.zoomOut}
            icon={<MinusIcon weight="bold" />}
            onClick={() => zoom.current?.(-1)}
          />
        </div>
      </div>
      {children}
      {unavailable && (
        <p role="status" className="map-unavailable">
          {t.map.unavailable}
        </p>
      )}
      <p className="map-credit">
        {points.line.length > 1 && t.map.approximate}©{' '}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
          OpenStreetMap
        </a>
        {t.common.osmAfter}
      </p>
    </section>
  )
}
