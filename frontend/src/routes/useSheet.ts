import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { canMove } from '@/motion/motion'

const stops = ['list', 'both', 'map'] as const
type Sheet = (typeof stops)[number]
type Heights = Record<Sheet, number>
type Drag = {
  id: number
  startY: number
  startHeight: number
  y: number
  time: number
  velocity: number
}

/** NFR-19. Project the last velocity in px/ms by 155 ms, then snap to the nearest height. */
export function snapSheet(y: number, velocity: number, heights: Heights): Sheet {
  const projection = y + 155 * velocity
  return stops.reduce((best, key) =>
    Math.abs(heights[key] - projection) < Math.abs(heights[best] - projection) ? key : best,
  )
}

/** UI-03, FR-56, NFR-19–20. Move the map's clipping edge with the handle. Leaflet fits
 * only once at rest, so a drag cannot trigger a tile request on each frame. */
export function useSheet() {
  const [sheet, select] = useState<Sheet>('both')
  const panel = useRef<HTMLElement>(null)
  const drag = useRef<Drag | null>(null)
  const frame = useRef(0)
  const mapHeight = useRef(0)
  useEffect(() => () => cancelAnimationFrame(frame.current), [])
  function heights(): Heights {
    const h = window.innerHeight
    return { list: 0, both: Math.min(440, Math.max(285, h * 0.4)), map: Math.max(385, h - 215) }
  }
  function current() {
    return (
      panel.current?.querySelector<HTMLElement>('.route-map')?.getBoundingClientRect().height ?? 0
    )
  }
  function place(height: number) {
    const node = panel.current!
    if (!node.hasAttribute('data-moving')) {
      const canvas = node.querySelector<HTMLElement>('.route-map-layer')
      mapHeight.current = canvas?.offsetHeight || mapHeight.current || heights().both
      node.style.setProperty('--rest-height', mapHeight.current + 'px')
      node.dataset.moving = ''
    }
    node.style.setProperty('--sheet-zoom', String(Math.max(1, height / mapHeight.current)))
    node.style.setProperty('--sheet-height', Math.max(0, height) + 'px')
  }
  function settle(next: Sheet, velocity = 0) {
    const node = panel.current
    if (!node) return
    cancelAnimationFrame(frame.current)
    const from = current(),
      to = heights()[next]
    select(next)
    function finish() {
      if (!panel.current) return
      panel.current.style.removeProperty('--sheet-height')
      panel.current.style.removeProperty('--rest-height')
      panel.current.style.removeProperty('--sheet-zoom')
      delete panel.current.dataset.moving
      panel.current.dispatchEvent(new Event('sheetsettled'))
      if (next === 'map' && window.innerWidth <= 960) {
        const controls = panel.current.querySelector('.sheet-controls')
        if (controls && controls.getBoundingClientRect().bottom > window.innerHeight - 92) {
          controls.scrollIntoView({ block: 'end', behavior: canMove() ? 'smooth' : 'instant' })
        }
      }
    }
    if (!canMove() || Math.abs(to - from) < 1) {
      frame.current = requestAnimationFrame(finish)
      return
    }
    place(from)
    const start = performance.now()
    function tick(now: number) {
      if (!panel.current) return
      const time = Math.max(0, (now - start) / 1000)
      // Underdamped spring with an initial velocity continuous with the last drag sample.
      const difference = from - to
      const offset =
        Math.exp(-13 * time) *
        (difference * Math.cos(13 * time) +
          (difference + (1000 * velocity) / 13) * Math.sin(13 * time))
      if (time >= 0.48) {
        finish()
        return
      }
      place(to + offset)
      frame.current = requestAnimationFrame(tick)
    }
    frame.current = requestAnimationFrame(tick)
  }
  function release(e: PointerEvent<HTMLDivElement>, cancelled = false) {
    const state = drag.current
    if (!state || e.pointerId !== state.id) return
    drag.current = null
    const velocity = e.timeStamp - state.time > 90 ? 0 : state.velocity
    if (cancelled || Math.abs(state.y - state.startY) < 4) settle(sheet)
    else settle(snapSheet(current(), velocity, heights()), velocity)
  }
  return {
    panel,
    sheet,
    settle,
    handle: {
      onPointerDown(e: PointerEvent<HTMLDivElement>) {
        if (!e.isPrimary || e.button !== 0) return
        cancelAnimationFrame(frame.current)
        const height = current()
        drag.current = {
          id: e.pointerId,
          startY: e.clientY,
          startHeight: height,
          y: e.clientY,
          time: e.timeStamp,
          velocity: 0,
        }
        e.currentTarget.setPointerCapture(e.pointerId)
        place(height)
      },
      onPointerMove(e: PointerEvent<HTMLDivElement>) {
        const state = drag.current
        if (!state || state.id !== e.pointerId) return
        const delta = e.clientY - state.y
        const elapsed = Math.max(8, e.timeStamp - state.time)
        state.velocity = Math.max(
          -1.8,
          Math.min(1.8, (delta / elapsed) * 0.7 + state.velocity * 0.3),
        )
        state.y = e.clientY
        state.time = e.timeStamp
        const target = state.startHeight + state.y - state.startY
        const max = heights().map
        place(target > max ? max + (target - max) * 0.18 : target)
      },
      onPointerUp: (e: PointerEvent<HTMLDivElement>) => release(e),
      onPointerCancel: (e: PointerEvent<HTMLDivElement>) => release(e, true),
      onLostPointerCapture: (e: PointerEvent<HTMLDivElement>) => release(e, true),
    },
  }
}
