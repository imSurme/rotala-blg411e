import type { Polyline } from 'leaflet'
import { canMove, watchMotion } from './motion'

const duration = 950
const leadIn = 220

/** FR-56, NFR-20. Draw the strokes of each leg together, in visit order.
 * A tile arriving mid-animation can replace a connector without restarting the sequence. */
export function traceRoute(legs: Polyline[][], started: number, arrows?: HTMLCanvasElement) {
  const elapsed = performance.now() - started
  if (!canMove() || typeof SVGPathElement === 'undefined' || elapsed >= duration + leadIn) return
  const paths = legs.map((leg) => {
    const strokes = leg.map((line) => line.getElement()).filter(
      (node): node is SVGPathElement => node instanceof SVGPathElement,
    )
    return { strokes, length: strokes[0]?.getTotalLength() ?? 0 }
  })
  const total = paths.reduce((sum, part) => sum + part.length, 0)
  if (!total) return
  const animations: Animation[] = []
  let delay = leadIn - elapsed
  for (const { strokes, length } of paths) {
    if (!length) continue
    const time = duration * length / total
    if (delay + time > 0) {
      const dash = String(length + 2)
      for (const stroke of strokes) {
        const trace = stroke.animate(
          [
            { strokeDasharray: dash, strokeDashoffset: dash },
            { strokeDasharray: dash, strokeDashoffset: '0' },
          ],
          { id: 'route-trace', delay, duration: time, fill: 'backwards' },
        )
        animations.push(trace)
      }
    }
    delay += time
  }
  if (arrows) {
    arrows.getAnimations().forEach((a) => a.cancel())
    animations.push(arrows.animate([{ opacity: 0 }, { opacity: 1 }], {
      delay, duration: 180, fill: 'backwards',
    }))
  }
  watchMotion(animations)
}
