import { createContext, useContext, type RefObject } from 'react'
import { canMove } from './motion'

export interface Flight {
  route: string
  source: DOMRect
  src: string
  toDetail: boolean
  time: number
}
export const FlightContext = createContext<RefObject<Flight | null> | null>(null)

/** FR-60, UI-03/07. Record only the decorative photo, never the card's text.
 * A route fetch and a lazy import can intervene before the destination exists. */
export function useCoverFlight() {
  const flight = useContext(FlightContext)
  return (cover: HTMLImageElement | null, route: string, toDetail: boolean) => {
    if (!cover || !flight) return
    flight.current = {
      route,
      src: cover.getAttribute('src') ?? cover.src,
      source: cover.getBoundingClientRect(),
      time: performance.now(),
      toDetail,
    }
  }
}

/** NFR-20. Animate a single inert image, preserving object-fit at both aspect ratios. */
export function landCover(image: HTMLImageElement, from: Flight) {
  const dest = image.getBoundingClientRect()
  if (
    !canMove() ||
    !from.source.width ||
    !dest.width ||
    performance.now() - from.time > 1800 ||
    from.source.bottom < 0 ||
    from.source.top > innerHeight ||
    dest.top > innerHeight
  )
    return
  const ghost = image.cloneNode(false) as HTMLImageElement
  ghost.loading = 'eager'
  ghost.className = 'cover-flight'
  const rect = (r: DOMRect) => ({
    left: r.x + 'px',
    top: r.y + 'px',
    width: r.width + 'px',
    height: r.height + 'px',
  })
  const radius = getComputedStyle(image).borderRadius
  document.body.appendChild(ghost)
  image.style.visibility = 'hidden'
  const animation = ghost.animate(
    [
      { ...rect(from.source), borderRadius: from.toDetail ? '24px 24px 0 0' : '18px' },
      { ...rect(dest), borderRadius: radius },
    ],
    { duration: 510, easing: 'cubic-bezier(.2,.84,.24,1.015)', fill: 'both' },
  )
  const clean = () => {
    ghost.remove()
    image.style.removeProperty('visibility')
  }
  animation.onfinish = clean
  return () => {
    animation.cancel()
    clean()
  }
}
