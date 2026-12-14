// Schematic connectors for FR-56. Shortbread is a drawing source,
// not a pedestrian routing database. Do not derive directions or times.
import L from 'leaflet'
const zoom = 14,
  unit = 16

const forbidden = new Set([
  'motorway',
  'motorway_link',
  'trunk',
  'trunk_link',
  'rail',
  'tram',
  'light_rail',
  'subway',
  'construction',
  'proposed',
  'busway',
  'runway',
  'taxiway',
  'monorail',
  'ferry',
])
export function connectors(map, places, tiles) {
  // Keep work bounded. Longer routes retain the dotted visit-order line.
  if (places.length > 9 || tiles.size > 32) return

  const stops = places.map((s) => map.project(s.coords, zoom).multiplyBy(unit))
  const box = L.bounds(stops).pad(0.5)
  const graph = new Map()
  const key = (x, y) => x * 1e8 + y
  function node(x, y) {
    const k = key(x, y)
    if (!graph.has(k)) graph.set(k, { x, y, edges: new Map() })
    return graph.get(k)
  }
  function join(a, b, w = 1) {
    if (a === b || a.edges.has(b)) return
    const d = Math.hypot(a.x - b.x, a.y - b.y) * w
    a.edges.set(b, d)
    b.edges.set(a, d)
  }
  for (const t of tiles) {
    const { coords, links } = t.features
    if (coords.z !== zoom) continue
    for (const { ring, kind } of links) {
      if (forbidden.has(kind)) continue
      let last
      for (const p of ring) {
        const x = coords.x * 4096 + Math.round(p.x * unit),
          y = coords.y * 4096 + Math.round(p.y * unit)
        if (!box.contains([x, y])) {
          last = null
          continue
        }
        if (graph.size >= 9000) return
        const current = node(x, y)
        if (last) join(last, current, kind === 'service' ? 1.45 : kind === 'pedestrian' ? 0.9 : 1)
        last = current
      }
    }
  }
  if (!graph.size) return
  // Quantized/clipped street endpoints can miss their intersection by a pixel.
  for (const a of graph.values())
    if (a.edges.size <= 1) {
      for (let x = -3; x <= 3; x++)
        for (let y = -3; y <= 3; y++) {
          const b = graph.get(key(a.x + x, a.y + y))
          if (b) join(a, b, 1.8)
        }
    }
  // Connect an endpoint to the closest point on a through street when its
  // junction was removed by vector simplification.
  const cells = new Map(),
    bucket = (x, y) => key(Math.floor(x / 16), Math.floor(y / 16))
  for (const a of graph.values())
    for (const b of a.edges.keys()) {
      if (a.x > b.x || (a.x === b.x && a.y >= b.y)) continue
      const n = Math.ceil(Math.hypot(a.x - b.x, a.y - b.y) / 12)
      for (let i = 0; i <= n; i++) {
        const k = bucket(a.x + ((b.x - a.x) * i) / n, a.y + ((b.y - a.y) * i) / n)
        if (!cells.has(k)) cells.set(k, [])
        cells.get(k).push([a, b])
      }
    }
  for (const a of graph.values())
    if (a.edges.size === 1) {
      let best = 3.5,
        pair
      for (let x = -1; x <= 1; x++)
        for (let y = -1; y <= 1; y++)
          for (const [b, d] of cells.get(bucket(a.x + x * 16, a.y + y * 16)) || []) {
            if (a === b || a === d) continue
            const u = d.x - b.x,
              v = d.y - b.y,
              h = ((a.x - b.x) * u + (a.y - b.y) * v) / (u * u + v * v)
            if (h < 0 || h > 1) continue
            const dist = Math.hypot(b.x + u * h - a.x, b.y + v * h - a.y)
            if (dist < best) {
              best = dist
              pair = [b, d]
            }
          }
      if (pair) {
        join(a, pair[0])
        join(a, pair[1])
      }
    }
  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
  function solve(start, end) {
    const nodes = [...graph.values()]
    const near = (p) => {
      const opts = nodes.map((n) => [n, distance(n, p)]).sort((a, b) => a[1] - b[1])

      return opts.slice(0, 300).filter(([, d]) => d <= Math.min(290, opts[0][1] + 150))
    }
    const open = new Set(),
      cost = new Map(),
      parents = new Map()
    for (const [n, d] of near(start)) {
      open.add(n)
      cost.set(n, 4 * d)
    }
    const targets = new Map(near(end))
    let finish,
      limit = Infinity
    while (open.size) {
      let a,
        min = Infinity
      for (const n of open)
        if (cost.get(n) < min) {
          min = cost.get(n)
          a = n
        }
      if (min >= limit) break
      open.delete(a)
      if (targets.has(a) && min + 4 * targets.get(a) < limit) {
        limit = min + 4 * targets.get(a)
        finish = a
      }
      for (const [next, d] of a.edges)
        if (min + d < (cost.get(next) ?? Infinity)) {
          cost.set(next, min + d)
          open.add(next)
          parents.set(next, a)
        }
    }
    const pts = []
    for (let n = finish; n; n = parents.get(n)) pts.unshift(n)
    const length = pts.reduce((d, p, i) => d + (i ? distance(p, pts[i - 1]) : 0), 0)
    if (!finish || pts.length < 2 || length > distance(start, end) * 2.45) {
      return null
    }
    return pts.map((n) => map.unproject(L.point(n.x / unit, n.y / unit), zoom))
  }
  const result = stops.slice(1).map((b, i) => solve(stops[i], b))

  return result
}
