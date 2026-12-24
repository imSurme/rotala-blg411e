import { traceRoute } from '@/motion/traceRoute'
import { GlassButton } from '@/components/ui/glass'
import { PlusIcon, MinusIcon } from '@phosphor-icons/react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import { texts, useLanguage, useTexts } from '@/i18n'
import { tileLayer } from './tileLayer'
import { MAP_LIMITS, TILE_URL, type LatLon, type MapPoints } from './mapPoints'
import type { TransitSuggestion } from '@/api/transit'

import { badgeName, lineColors, tipDirection, type LegPaths } from './transitFormat'

/** An element with a class and text; text is never read as HTML. */
function el(tag: string, className: string, ...children: (Node | string)[]): HTMLElement {
  const node = document.createElement(tag)
  node.className = className
  node.append(...children)
  return node
}

/**
 * The small window over a leg, laid out like a transit app: the time, a row per ride with its
 * line's badge, where to get on and off, and the walk; a walk or drive as one row.
 */
function tip(leg: MapLeg): HTMLElement {
  const suggestion = leg.suggestion
  if (!suggestion) {
    const dot = el('i', 'leg-dot')
    dot.style.background = leg.mode === 'walking' ? WALK_COLOR : '#2349b8'
    return el('div', 'leg-card leg-card-plain', dot, leg.label)
  }
  const t = texts()
  const rides = suggestion.lines.map((line) => {
    const vehicle = line.vehicle ? t.transit.vehicles[line.vehicle] : undefined
    const badge = el('span', 'leg-badge', badgeName(line))
    const colors = lineColors(line.color)
    badge.style.background = colors.badge
    badge.style.color = colors.text
    const detail = [
      vehicle,
      line.stop_count != null ? t.transit.stops(line.stop_count) : undefined,
      t.common.minutes(line.minutes),
    ].filter(Boolean)
    const stops = line.from_stop && line.to_stop ? `${line.from_stop} → ${line.to_stop}` : ''
    return el(
      'div',
      'leg-ride',
      badge,
      el('div', 'leg-ride-text', el('span', '', stops), el('small', '', detail.join(' · '))),
    )
  })
  return el(
    'div',
    'leg-card',
    el(
      'div',
      'leg-card-head',
      el('b', '', '~' + t.common.minutes(suggestion.minutes)),
      el('span', '', t.transit.title),
    ),
    ...rides,
    el('div', 'leg-walk', t.transit.walkingInAll(t.common.minutes(suggestion.walking_minutes))),
    ...(leg.otherDate ? [el('div', 'leg-walk', t.transit.estimated)] : []),
  )
}

/** The traveler asked for less motion. */
const still = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Every point of a leg as it is drawn: a suggestion instead of the leg's own way. */
const legPoints = ({ from, to, transit, path }: MapLeg): LatLon[] => [
  from,
  to,
  ...(transit
    ? [...transit.walks.flat(), ...transit.rides.flatMap((r) => r.points)]
    : (path ?? [])),
]

const ISTANBUL: LatLon = [41.0082, 28.9784]
const WALK_COLOR = '#1f2937'
/** How much wider than its path a leg's white casing is, in pixels. */
const CASING = 4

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
  /** The visits marked as visited, by place id (FR-81). */
  visited?: ReadonlySet<number>
  selected?: number
  /** Selected leg key (visit place id or negative accommodation stop position). */
  selectedLeg?: number
  /**
   * The day's legs, each drawn in its own style instead of one line through the visits: a public
   * transport suggestion as its walks (dotted) and rides (in their lines' colours), a walk dotted,
   * a drive as a plain line (FR-56, FR-69).
   */
  legs?: MapLeg[]
  /** Called with the leg's visit when its path is clicked. */
  onPickLeg?: (visit: number) => void
  /** Raised on each choice of a visit: frames the leg to the chosen visit (or the visit). */
  focus?: number
}

/** A leg between two points of the day, as planned, with its transit suggestion if it has one. */
export interface MapLeg {
  /** The place id of the visit the leg arrives at. */
  visit: number
  /** Shown in a small window over the path: "Walk 8 min", or the suggestion. */
  label: string
  mode: 'walking' | 'driving'
  from: LatLon
  to: LatLon
  transit?: LegPaths
  /** Its way along the streets, from pin to pin; without one it is a straight line (FR-80). */
  path?: LatLon[]
  /** The leg's suggestion, for the small window over its path. */
  suggestion?: TransitSuggestion
  /** The suggestion is for the same weekday and hour soon, not for the trip's date. */
  otherDate?: boolean
}

/**
 * The map of one day (WBS-8.2): numbered markers for the visits in visit order joined by a line,
 * a separate marker for the accommodation, no marker for meal breaks, and the OpenStreetMap
 * credit linked to its copyright page. Interactive markers share the timeline selection.
 * With `legs`, each leg is drawn in its own style instead; a drawn suggestion adds the credit "via
 * Google" (FR-69, R17 #177), and a way along the streets the credit of openrouteservice (FR-80).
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
  visited,
  selected = -1,
  selectedLeg,
  legs,
  onPickLeg,
  focus = 0,
}: RouteMapProps) {
  const t = useTexts()
  const language = useLanguage()
  const suggested = !!legs?.some((leg) => leg.transit)
  // A suggestion is drawn instead of the leg's own way.
  const streets = !!legs?.some((leg) => leg.path && !leg.transit)
  const straight = !legs?.length || legs.some((leg) => !leg.path && !leg.transit)
  const chosenLeg = selectedLeg ?? points.visits[selected]?.id
  const container = useRef<HTMLDivElement>(null)
  const [unavailable, setUnavailable] = useState(false)

  const draw = useRef<((points: MapPoints, select: RouteMapProps['onSelect']) => void) | undefined>(
    undefined,
  )
  const highlight =
    useRef<
      (
        index: number,
        changes: RouteMapProps['updates'],
        visited: RouteMapProps['visited'],
        pan: boolean,
      ) => void
    >(undefined)
  // The last choice the camera has framed; a newer one is about to fly, so no jump before it.
  const framed = useRef(focus)
  const zoom = useRef<((delta: number) => void) | undefined>(undefined)
  const reset = useRef<() => void>(undefined)
  const frame = useRef<((visit: number | undefined) => void) | undefined>(undefined)
  const follow = useRef<() => void>(undefined)
  const pickLeg = useRef(onPickLeg)
  useEffect(() => {
    pickLeg.current = onPickLeg
  }, [onPickLeg])
  const drawLegs = useRef<
    ((legs: MapLeg[] | undefined, visit: number | undefined) => void) | undefined
  >(undefined)
  useEffect(() => {
    let observer: ResizeObserver | undefined
    const scope = container.current?.closest('#day-panel')
    let afterSheet: (() => void) | undefined
    if (!container.current) return
    let map: L.Map | undefined
    try {
      const tiles = tileLayer(tileUrl)
      const m = (map = L.map(container.current, {
        ...MAP_LIMITS,
        attributionControl: false,
        zoomControl: false,
        zoomSnap: 0.25,
      }))
      // Wide views get smaller pins (map.css), so close places overlap less.
      const sizePins = () => container.current?.classList.toggle('zoomed-out', m.getZoom() < 14)
      m.on('load zoomend', sizePins)
      // While zooming, Leaflet stretches the drawn paths until it draws them again: hide them.
      m.on('zoomstart', () => container.current?.classList.add('map-zooming'))
      m.on('zoomend', () => container.current?.classList.remove('map-zooming'))
      zoom.current = (delta) => {
        m.setZoom(m.getZoom() + delta)
      }
      L.control.scale({ imperial: false }).addTo(m)
      // Under the markers, which are added later.
      const routeLine = L.layerGroup().addTo(m)
      const overlays = L.layerGroup().addTo(m)
      // The legs to draw instead of one line through the visits; undefined draws that line.
      let current: MapLeg[] | undefined
      // The legs of the last drawing of the day's places: a leg not among them is new and is
      // traced after a change, as the single line is (FR-56, NFR-20; #219 review, Celil 11).
      let drawnLegs = new Set<string>()
      const legKey = (leg: MapLeg) => JSON.stringify([leg.from, leg.to])
      // The leg to the chosen visit in full; the others faint, so the day stays readable.
      let chosen: number | undefined
      const look = (leg: MapLeg) => {
        const full = chosen === undefined || leg.visit === chosen
        return { opacity: full ? 0.95 : 0.45, thinner: full ? 0 : 1 }
      }
      // A leg's path on a white casing, as on transit maps, so it stands out from the streets.
      const path = (
        points: LatLon[],
        { opacity, thinner }: ReturnType<typeof look>,
        { weight, ...line }: L.PolylineOptions & { weight: number },
      ) => {
        const shared = { opacity, interactive: false }
        L.polyline(points, {
          ...shared,
          color: '#ffffff',
          weight: weight + CASING - thinner,
        }).addTo(routeLine)
        return L.polyline(points, { ...shared, ...line, weight: weight - thinner }).addTo(routeLine)
      }
      const walk = (points: LatLon[], style: ReturnType<typeof look>) =>
        path(points, style, { color: WALK_COLOR, weight: 4, dashArray: '1 7', lineCap: 'round' })
      // `places`: a drawing of the day's places, which also notes its legs for the next one.
      const drawLine = (trace: boolean, places = false) => {
        routeLine.clearLayers()
        if (!current) {
          if (line.length < 2) return
          const path = L.polyline(line, { color: '#2349b8', weight: 4 }).addTo(routeLine)
          if (trace) traceRoute(path)
          return
        }
        // The chosen leg last, so it lies on top.
        const ordered = [...current].sort(
          (x, y) => Number(x.visit === chosen) - Number(y.visit === chosen),
        )
        const before = drawnLegs
        if (places) drawnLegs = new Set(current.map(legKey))
        for (const leg of ordered) {
          const style = look(leg)
          const fresh = trace && !before.has(legKey(leg))
          const show = (path: L.Polyline) => {
            if (fresh) traceRoute(path)
            return path
          }
          // A wide invisible line over each part: the thin paths are hard to point at.
          // Only the leg to the chosen visit opens its window; a faint one is chosen by a click.
          const open = chosen === undefined || leg.visit === chosen
          const hit = (points: LatLon[]) => {
            const line = L.polyline(points, { opacity: 0, weight: 16, className: 'leg-hit' })
            if (open) {
              line.bindTooltip(tip(leg), { sticky: true, direction: 'top', className: 'leg-tip' })
              // Measured once the window is there, then again as the pointer moves along the path.
              const place = () => {
                const tooltip = line.getTooltip()
                const card = tooltip?.getElement()
                const at = tooltip?.getLatLng()
                if (!tooltip || !card || !at) return
                const direction = tipDirection(
                  m.latLngToContainerPoint(at),
                  { x: card.offsetWidth, y: card.offsetHeight },
                  m.getSize(),
                )
                if (tooltip.options.direction === direction) return
                tooltip.options.direction = direction
                tooltip.update()
              }
              line.on('tooltipopen mousemove', place)
            }
            line.on('click', () => pickLeg.current?.(leg.visit)).addTo(routeLine)
          }
          if (leg.transit) {
            for (const points of leg.transit.walks) show(walk(points, style))
            for (const ride of leg.transit.rides) {
              show(path(ride.points, style, { color: lineColors(ride.color).path, weight: 6 }))
            }
            const parts = [...leg.transit.walks, ...leg.transit.rides.map((r) => r.points)]
            for (const part of parts.length ? parts : [[leg.from, leg.to]]) hit(part)
          } else {
            const way = leg.path ?? [leg.from, leg.to]
            if (leg.mode === 'walking') show(walk(way, style))
            else show(path(way, style, { color: '#2349b8', weight: 4 }))
            hit(way)
          }
        }
      }
      // The height the stop's card takes at the bottom, with half a pin above it.
      const below = () => {
        const { y } = m.getSize()
        const card = m.getContainer().closest('.route-map')?.querySelector('.floating-stop')
        const top = card instanceof HTMLElement ? card.offsetTop : 0
        return top ? Math.min(y - top + 18, y * 0.5) : Math.min(128, y * 0.35)
      }
      // The height the button takes at the top, with half a pin below it.
      const above = () => {
        const button = m.getContainer().closest('.route-map')?.querySelector('.fit-map')
        const bottom = button instanceof HTMLElement ? button.offsetTop + button.offsetHeight : 0
        return Math.max(40, Math.min(bottom + 18, m.getSize().y * 0.25))
      }
      // Room for the controls and the card.
      const margins = () => ({
        paddingTopLeft: [45, above()] as L.PointTuple,
        paddingBottomRight: [55, below()] as L.PointTuple,
        maxZoom: 16,
      })
      // Frames the leg to a newly chosen visit: its last visit, the visit and the path between.
      const focus = (all: LatLon[]) => {
        // A smooth camera move from the day to the leg, unless the traveler asked for less motion.
        if (still()) m.fitBounds(L.latLngBounds(all), { ...margins(), animate: false })
        else m.flyToBounds(L.latLngBounds(all), { ...margins(), duration: 0.7 })
      }
      drawLegs.current = (next, visit) => {
        if (visit === chosen && JSON.stringify(next) === JSON.stringify(current)) return
        current = next
        chosen = visit
        drawLine(false)
      }
      frame.current = (visit) => {
        const leg = current?.find((l) => l.visit === visit)
        const place = previous?.visits.find((v) => v.id === visit)
        if (leg) {
          focus(legPoints(leg))
          whole = false
          onLeg = visit
        } else if (place) focus([[place.lat, place.lon]])
      }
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

      // The camera shows the whole day, and not a place the traveler moved it to.
      let whole = true
      let framing = false
      // The visit whose leg the camera shows, until the traveler moves it.
      let onLeg: number | undefined
      let moving = false
      // The map is behind the list, or was and has not framed the day since.
      let hidden = false
      m.on('movestart', () => {
        moving = true
        if (framing) return
        whole = false
        onLeg = undefined
      })
      m.on('moveend', () => {
        moving = false
      })
      // The day as it is drawn: its places and the ways between them.
      const day = () => L.latLngBounds([...line, ...(current ?? []).flatMap(legPoints)])
      const frameDay = (move: () => void) => {
        framing = true
        move()
        framing = false
        whole = true
        onLeg = undefined
        hidden = false
      }
      const fit = () => {
        if (!m.getContainer().offsetWidth && m.getZoom() !== undefined) return
        m.invalidateSize({ animate: false })
        frameDay(() => {
          if (line.length) m.fitBounds(day(), { ...margins(), animate: false })
          else m.setView(ISTANBUL, 13)
        })
      }
      // The button moves the camera back to the whole day as smoothly as it moves to a leg.
      reset.current = () => {
        if (!line.length || still()) return fit()
        frameDay(() => m.flyToBounds(day(), { ...margins(), duration: 0.7 }))
      }
      // The ways arrive after the first drawing and can leave the view: the camera follows them,
      // unless the traveler has moved it. A map behind the list is framed when it comes back.
      follow.current = () => {
        if (!m.getContainer().offsetWidth || scope?.hasAttribute('data-moving')) return
        const { x, y } = m.getSize()
        // Leaflet cannot fly in a frame without a size.
        if (!x || !y) return
        const leg = current?.find((l) => l.visit === onLeg)
        if (!line.length || !(whole || leg)) return
        const clear = L.latLngBounds(
          m.containerPointToLatLng([12, 12]),
          m.containerPointToLatLng([x - 12, y - below() + 8]),
        )
        if (!moving && clear.contains(leg ? L.latLngBounds(legPoints(leg)) : day())) return
        if (leg) frame.current?.(leg.visit)
        else reset.current?.()
      }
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
            node?.addEventListener('keydown', (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                select(visit.id)
              }
            })
          }
        }
        drawLine(trace, true)
      }
      if (typeof ResizeObserver !== 'undefined') {
        afterSheet = fit
        scope?.addEventListener('sheetsettled', fit)
        observer = new ResizeObserver(() => {
          if (!m.getContainer().offsetWidth) hidden = true
          else if (scope?.hasAttribute('data-moving')) return
          // A turned phone or its address bar does not take the traveler's own view away.
          else if (whole || hidden) fit()
          else m.invalidateSize({ animate: false })
        })
        observer.observe(container.current)
      }
      // The chosen stop the camera has moved to: drawing it again, e.g. in a new language, is no new
      // choice and leaves the traveler's own view alone.
      let seen: number | undefined
      highlight.current = (index, changes, visited, pan) => {
        if (!previous) return
        const { visits } = previous
        markers.forEach((marker, i) => {
          const node = marker.getElement()
          node?.classList.toggle('chosen', index === i)
          const { id, number, name } = visits[i]
          const been = !!visited?.has(id)
          const face = node?.querySelector('.map-pin')
          face?.classList.toggle('is-updated', !!changes?.has(id))
          face?.classList.toggle('is-visited', been)
          if (lastSelect)
            node?.setAttribute('aria-label', texts().map.select(number, name, been))
          marker.setZIndexOffset(index === i ? 1000 : 0)
          if (lastSelect) node?.setAttribute('aria-pressed', String(index === i))
        })
        const stop = index < 0 ? undefined : visits[index]
        if (pan && stop && stop.id !== seen)
          m.panInside([stop.lat, stop.lon], {
            paddingTopLeft: [32, above() - 8],
            paddingBottomRight: [45, below() - 8],
            animate: false,
          })
        seen = stop?.id
      }
    } catch {
      // E.g. a tile address with an unknown placeholder: the failure stays inside the map.
      setUnavailable(true)
    }
    return () => {
      if (afterSheet) scope?.removeEventListener('sheetsettled', afterSheet)
      observer?.disconnect()
      draw.current = undefined
      drawLegs.current = undefined
      frame.current = undefined
      follow.current = undefined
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
  // Before the drawing below, so the first drawing already has the legs.
  useEffect(() => {
    try {
      drawLegs.current?.(legs, chosenLeg)
    } catch {
      setUnavailable(true)
    }
  }, [legs, chosenLeg, tileUrl])
  useEffect(() => {
    try {
      draw.current?.(points, onSelect)
      highlight.current?.(selected, updates, visited, focus === framed.current)
    } catch {
      setUnavailable(true)
    }
  }, [points, tileUrl, onSelect, selected, updates, visited, language, focus])
  useEffect(() => {
    try {
      follow.current?.()
    } catch {
      setUnavailable(true)
    }
  }, [legs])
  // After the drawing, so a choice frames the leg the drawing has just put in front.
  useEffect(() => {
    if (focus !== framed.current) {
      framed.current = focus
      frame.current?.(chosenLeg)
    }
    // Only a new choice moves the camera, not a new drawing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus])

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
        {points.line.length > 1 && straight && t.map.approximate}
        {!tileUrl && (
          <>
            ©{' '}
            <a href="https://openmaptiles.org/" target="_blank" rel="noreferrer">
              OpenMapTiles
            </a>{' '}
          </>
        )}
        ©{' '}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
          OpenStreetMap
        </a>
        {t.common.osmAfter}
        {streets && (
          <>
            {' '}
            · ©{' '}
            <a href="https://openrouteservice.org/" target="_blank" rel="noreferrer">
              openrouteservice
            </a>{' '}
            by HeiGIT
          </>
        )}
        {suggested && <span className="transit-credit"> · {t.transit.via}</span>}
      </p>
    </section>
  )
}
