import type { Polyline } from 'leaflet'
import { canMove, watchMotion } from './motion'

/** FR-56, NFR-20. Draw the revised line once, in visit order. */
export function traceRoute(line: Polyline) {
  const stroke = line.getElement()
  if (!canMove() || typeof SVGPathElement === 'undefined' || !(stroke instanceof SVGPathElement))
    return
  const length = stroke.getTotalLength()
  if (!length) return
  const dash = String(length + 2)
  watchMotion([
    stroke.animate(
      [
        { strokeDasharray: dash, strokeDashoffset: dash },
        { strokeDasharray: dash, strokeDashoffset: '0' },
      ],
      { id: 'route-trace', delay: 220, duration: 950, fill: 'backwards' },
    ),
  ])
}
