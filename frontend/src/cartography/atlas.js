import L from 'leaflet'
import { VectorTile } from '@mapbox/vector-tile'
import Pbf from 'pbf'

import { traceRoute } from '@/motion/traceRoute'
import { connectors } from './links'
const source =
  import.meta.env.VITE_VECTOR_URL?.trim() ||
  'https://vector.openstreetmap.org/shortbread_v1/{z}/{x}/{y}.mvt'
const parks = new Set([
  'grass',
  'park',
  'garden',
  'forest',
  'meadow',
  'wood',
  'nature_reserve',
  'village_green',
  'recreation_ground',
  'cemetery',
  'allotments',
  'scrub',
  'playground',
  'pitch',
  'grassland',
  'orchard',
])
const main = new Set([
  'motorway',
  'trunk',
  'primary',
  'motorway_link',
  'trunk_link',
  'primary_link',
])
const big = new Set(['secondary', 'tertiary', 'secondary_link', 'tertiary_link'])
const tiny = new Set(['steps', 'footway', 'path', 'cycleway', 'service', 'track', 'bridleway'])
const rail = new Set([
  'rail',
  'subway',
  'tram',
  'monorail',
  'light_rail',
  'construction',
  'proposed',
  'funicular',
])
const sea = '#a1d7f4',
  ground = '#f1f2ee'
function append(path, parts) {
  for (const part of parts) {
    if (!part.length) continue
    path.moveTo(part[0].x, part[0].y)
    for (let i = 1; i < part.length; i++) path.lineTo(part[i].x, part[i].y)
  }
}
/** Decode only the visible map features used for FR-56. */
function parse(buffer, coords) {
  const layers = new VectorTile(new Pbf(new Uint8Array(buffer))).layers
  const names = [],
    roads = [],
    links = [],
    shapes = {},
    points = []
  const path = (k) => shapes[k] ?? (shapes[k] = new Path2D())
  const each = (id, cb) => {
    const l = layers[id]
    if (!l) return
    for (let i = 0; i < l.length; i++) {
      const f = l.feature(i),
        k = 256 / f.extent,
        g = f.loadGeometry()
      for (const ring of g)
        for (const p of ring) {
          p.x *= k
          p.y *= k
        }
      cb(g, f.properties, f.type)
    }
  }
  for (const id of ['land', 'sites'])
    each(id, (g, p) => {
      if (parks.has(p.kind)) append(path('park'), g)
      else if (['university', 'school', 'hospital', 'college'].includes(p.kind))
        append(path('site'), g)
      else if (['commercial', 'retail', 'marketplace', 'tourism'].includes(p.kind))
        append(path('shopping'), g)
    })
  for (const id of [
    'water_polygons',
    'ocean',
    'pier_polygons',
    'pier_lines',
    'street_polygons',
    'buildings',
  ])
    each(id, (g) => append(path(id), g))
  each('water_lines', (g, p) => {
    if (!p.tunnel) append(path('river'), g)
  })
  each('streets', (g, p) => {
    if (p.rail || rail.has(p.kind) || p.tunnel) return
    const tier = main.has(p.kind)
      ? 4
      : big.has(p.kind)
        ? 3
        : tiny.has(p.kind)
          ? 0
          : p.kind === 'residential' || p.kind === 'living_street'
            ? 1
            : 2
    append(path('s' + tier), g)
    if (coords.z === 14 && p.foot !== 'no') for (const ring of g) links.push({ ring, kind: p.kind })
  })
  each('bridges', (g, p, t) => append(path(t === 3 ? 'bridge' : 'bridgeLine'), g))
  each('ferries', (g) => append(path('ferry'), g))
  each('place_labels', (g, p) => {
    if (p.name && g[0]?.length) names.push({ ...g[0][0], name: p.name, kind: p.kind })
  })
  each('pois', (g, p) => {
    if (
      p.name &&
      g[0]?.length &&
      ['museum', 'park', 'castle', 'marketplace', 'gallery', 'monument'].includes(p.kind)
    )
      points.push({ ...g[0][0], name: p.name, kind: p.kind })
  })
  each('public_transport', (g, p) => {
    if (
      p.name &&
      g[0]?.length &&
      ['station', 'tram_stop', 'ferry_terminal', 'subway_entrance'].includes(p.kind)
    )
      points.push({ ...g[0][0], name: p.name, kind: p.kind })
  })
  each('street_labels', (g, p) => {
    if (
      !p.name ||
      p.tunnel ||
      p.name.includes('Tüneli') ||
      rail.has(p.kind) ||
      (tiny.has(p.kind) && p.kind !== 'footway')
    )
      return
    const name = p.name
      .replace(' Caddesi', ' Cd.')
      .replace(' Sokak', ' Sk.')
      .replace(' Sokağı', ' Sk.')
      .replace(' Bulvarı', ' Blv.')
      .replace(' Yokuşu', ' Ykş.')
    for (const ring of g) {
      let len = 0
      for (let i = 1; i < ring.length; i++) len += ring[i].dist(ring[i - 1])
      if (len < 4) continue
      roads.push({
        name,
        ring,
        rank: main.has(p.kind) ? 3 : big.has(p.kind) ? 2 : p.kind === 'pedestrian' ? 1 : 0,
        len,
      })
    }
  })
  return { shapes, names, roads, points, links, coords }
}
function base(c, { shapes: g }, zoom, s) {
  const fill = (k, color) => {
    if (g[k]) {
      c.fillStyle = color
      c.fill(g[k])
    }
  }
  const stroke = (k, color, w) => {
    if (g[k]) {
      c.strokeStyle = color
      c.lineWidth = w / s
      c.stroke(g[k])
    }
  }
  c.lineJoin = 'round'
  c.lineCap = 'round'
  c.fillStyle = ground
  c.fillRect(-0.28, -0.28, 256.56, 256.56)
  fill('site', '#e9e8f1')
  fill('shopping', '#f8edda')
  fill('park', '#bde3c6')
  fill('ocean', sea)
  fill('water_polygons', sea)
  stroke('river', sea, 2.2)
  fill('pier_polygons', ground)
  stroke('pier_lines', ground, 4)
  c.setLineDash([4 / s, 6 / s])
  stroke('ferry', '#71bce2', 1.4)
  c.setLineDash([])
  fill('street_polygons', '#fffdf9')
  if (zoom >= 14.8) {
    fill('buildings', zoom >= 16.9 ? '#e5e5e2' : '#e9e9e6')
    if (zoom >= 16.3) stroke('buildings', '#d8dad8', 0.62)
  }
  const u = Math.min(1.8, Math.max(0.26, 2 ** ((zoom - 16) / 1.6)))
  const widths = [2.1, 4.6, 6.7, 10.3, 14.5].map((w) => w * u)
  widths.forEach((w, i) => {
    if (i >= 1 && zoom > 13)
      stroke('s' + i, i >= 3 ? '#d2d4d6' : '#e1e2df', w + (i >= 3 ? 2 : 1.15))
  })
  widths.forEach((w, i) => {
    if (zoom > 14.4 || i) stroke('s' + i, i === 4 ? '#fff6d6' : '#ffffff', w)
  })
  fill('bridge', '#fff')
  stroke('bridgeLine', '#fff', 4.5 * u)
}
function drawLabels(c, m, tiles, stops, routes, selected, w, h, z) {
  const narrow = w < 490,
    points = stops.map((stop) => m.latLngToContainerPoint(stop.coords))
  const boxes = [],
    used = new Set(),
    roadList = [],
    names = [],
    transit = []
  const blocked = (x, y, dx, dy) => ({ x, y, dx, dy })
  const secure = (...args) => boxes.push(blocked(...args))
  const fits = (x, y, dx, dy) =>
    x >= dx + 2 &&
    x < w - dx - 2 &&
    y >= dy + 2 &&
    y < h - dy - 2 &&
    !boxes.some((b) => Math.abs(x - b.x) < b.dx + dx && Math.abs(y - b.y) < b.dy + dy)
  const room = (x, y, dx, dy) => {
    if (!fits(x, y, dx, dy)) return false
    secure(x, y, dx, dy)
    return true
  }
  const card = m
    .getContainer()
    .parentElement.querySelector('.floating-stop')
    ?.getBoundingClientRect()
  const sw = card?.width ?? 360,
    sh = card?.height ?? 86
  if (card) secure(w / 2, h - (narrow ? 24 : 32) - sh / 2, sw / 2 + 8, sh / 2 + 9)
  secure(w - 44, h - 10, 112, 13)
  secure(w - 30, 80, 31, 80)
  secure(47, h - 23, 46, 20)
  for (const p of points) secure(p.x, p.y, narrow ? 16 : 25, narrow ? 16 : 25)
  const routeDots = []
  for (const part of routes) {
    const line = part.map((p) => m.latLngToContainerPoint(p))
    for (let i = 1; i < line.length; i++) {
      const a = line[i - 1],
        b = line[i],
        count = Math.min(512, Math.ceil(a.distanceTo(b) / 12))
      for (let j = 0; j < count; j++) {
        const v = a.add(b.subtract(a).multiplyBy(j / count))
        if (v.x >= 0 && v.x <= w && v.y >= 0 && v.y <= h) routeDots.push(v)
      }
    }
  }
  function across(x, y, dx, dy) {
    return routeDots.some((p) => Math.abs(p.x - x) < dx + 4 && Math.abs(p.y - y) < dy + 4)
  }
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.lineJoin = 'round'
  const font = (weight, size, spacing = 0) => {
    c.font = weight + ' ' + size + 'px "Figtree Variable",Arial,sans-serif'
    c.letterSpacing = spacing + 'px'
  }
  const words = (name, x, y, color, halo = 3) => {
    c.strokeStyle = '#ffffffef'
    c.lineWidth = halo
    c.strokeText(name, x, y)
    c.fillStyle = color
    c.fillText(name, x, y)
  }

  for (const id of [selected, ...points.map((_, i) => i).filter((i) => i !== selected)]) {
    const p = points[id],
      sel = id === selected
    if (!p) continue
    if (p.x < 0 || p.x > w || p.y < 0 || p.y > h) continue
    const text = stops[id].n
    font(sel ? 790 : 720, narrow ? 12 : 14)
    let lines = [text]
    if (c.measureText(text).width > (narrow ? 100 : 159)) {
      const parts = text.split(' ')
      let i = 1
      for (let n = 1; n < parts.length; n++)
        if (
          Math.abs(parts.slice(0, n).join(' ').length - text.length / 2) <
          Math.abs(parts.slice(0, i).join(' ').length - text.length / 2)
        )
          i = n
      lines = [parts.slice(0, i).join(' '), parts.slice(i).join(' ')]
    }
    const dx = Math.max(...lines.map((n) => c.measureText(n).width)) / 2 + 4,
      dy = lines.length * (narrow ? 7 : 8) + 3
    const offset = sel ? (narrow ? 23 : 35) : narrow ? 18 : 27
    const candidates = [
      [1, 0],
      [-1, 0],
      [0, -1],
      [0, 1],
      [1, -0.86],
      [-1, -0.86],
      [1, 0.86],
      [-1, 0.86],
    ]
    const tryPlace = (avoid) => {
      for (const [a, b] of candidates) {
        const x = p.x + a * (dx + offset),
          y = p.y + b * (dy + offset)
        if (avoid && across(x, y, dx - 3, dy - 3)) continue
        if (!room(x, y, dx, dy)) continue
        lines.forEach((s, i) =>
          words(
            s,
            x,
            y + (i - (lines.length - 1) / 2) * (narrow ? 14 : 16),
            sel ? '#1438a0' : '#243e76',
            4.5,
          ),
        )
        return true
      }
    }
    if (!tryPlace(true)) tryPlace(false)
  }
  for (const { ox, oy, s, tile } of tiles) {
    const project = (p) => ({ ...p, x: p.x * s + ox, y: p.y * s + oy })
    names.push(...tile.names.map(project))
    transit.push(...tile.points.map(project))
    for (const r of tile.roads)
      if ((r.rank > 1 || z > 15.25) && r.len * s > 45)
        roadList.push({ ...r, s, ox, oy, len: r.len * s })
  }
  function symbol(x, y, kind) {
    const isTransit = kind === 'transit',
      isPark = kind === 'park',
      isShop = kind === 'market'
    const color = isTransit ? '#417fc2' : isPark ? '#358753' : isShop ? '#b37a30' : '#8771b8'
    c.save()
    c.translate(x, y)
    c.beginPath()
    c.arc(0, 0, 8, 0, Math.PI * 2)
    c.fillStyle = color
    c.fill()
    c.lineWidth = 1.8
    c.strokeStyle = 'white'
    c.stroke()
    c.fillStyle = 'white'
    if (isTransit) {
      font(800, 10)
      c.fillText('T', 0, 0.5)
    } else if (isPark) {
      c.fill(new Path2D('M0 -5 L4.5 2H1V5H-1V2H-4.5Z'))
    } else if (isShop) {
      c.lineWidth = 1.1
      c.stroke(new Path2D('M-4 -2L-4 4H4V-2ZM-2 -1V-3 A2 2 0 0 1 2 -3 V-1'))
    } else {
      c.fill(
        new Path2D(
          'M0 -5L5 -1.8H-5Z M-4 -1h1.6v4H-4Z M-.8 -1H.8V3H-.8Z M2.4 -1H4V3H2.4Z M-5 3.6H5V5H-5Z',
        ),
      )
    }
    c.restore()
  }
  const poi = (p, text, kind) => {
    if (used.has(text) || text.length > 32 || p.x < 0 || p.y < 0 || p.x > w || p.y > h) return false
    font(630, narrow ? 11.4 : 12.4)
    const color =
      kind === 'transit'
        ? '#35669c'
        : kind === 'park'
          ? '#2f7d55'
          : kind === 'market'
            ? '#986733'
            : '#736099'
    let lines = [text]
    if (text.length > 16) {
      const split = text.lastIndexOf(' ', Math.ceil(text.length * 0.62))
      if (split > 3) lines = [text.slice(0, split), text.slice(split + 1)]
    }
    const half = Math.max(...lines.map((s) => c.measureText(s).width)) / 2
    for (const sign of [1, -1]) {
      const mid = p.x + sign * (half + 13),
        x = p.x + sign * (half + 2)
      if (across(x, p.y, half + 17, 17) || !room(x, p.y, half + 23, lines.length * 7 + 11)) continue
      symbol(p.x, p.y, kind)
      lines.forEach((s, i) => words(s, mid, p.y + (i - (lines.length - 1) / 2) * 14, color, 3.2))
      used.add(text)
      return true
    }
    return false
  }
  if (z >= 14.75) {
    let max = narrow
      ? 2
      : Math.min(14, Math.floor((w * h) / 92000) + Math.max(0, Math.floor((z - 16) * 4)))
    for (const p of transit) {
      if (max <= 0) break
      if (stops.some((s) => s.n === p.name) || p.kind === 'subway_entrance') continue
      const kind = ['station', 'tram_stop', 'ferry_terminal'].includes(p.kind)
        ? 'transit'
        : p.kind === 'marketplace'
          ? 'market'
          : p.kind
      if (poi(p, p.name, kind)) max--
    }
  }
  for (const p of names) {
    if (used.has(p.name)) continue
    const text = p.name.replace(/ Mahallesi$/, '').toLocaleUpperCase('tr-TR')
    font(680, narrow ? 10.7 : 12.4, narrow ? 0.55 : 1.34)
    const dx = c.measureText(text).width / 2
    if (across(p.x, p.y, dx, 10) || !room(p.x, p.y, dx + (narrow ? 6 : 22), narrow ? 13 : 22))
      continue
    words(text, p.x, p.y, '#607086', 3.4)
    used.add(p.name)
  }
  if (z > 15.5) for (const p of transit) if (p.kind === 'subway_entrance') poi(p, p.name, 'transit')
  for (const r of roadList.sort((a, b) => b.rank - a.rank || b.len - a.len)) {
    if (used.has(r.name)) continue
    font(r.rank > 1 ? 660 : 550, r.rank > 1 ? 12 : 11.4)
    const tw = c.measureText(r.name).width
    if (tw + 8 > r.len) continue
    const pts = r.ring.map((p) => ({ x: p.x * r.s + r.ox, y: p.y * r.s + r.oy }))
    let cumulative = 0
    pts[0].length = 0
    for (let i = 1; i < pts.length; i++) {
      cumulative += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y)
      pts[i].length = cumulative
    }
    const at = (d) => {
      let i = 1
      while (i < pts.length - 1 && pts[i].length < d) i++
      const a = pts[i - 1],
        b = pts[i],
        u = (d - a.length) / (b.length - a.length || 1)
      return { x: a.x + (b.x - a.x) * u, y: a.y + (b.y - a.y) * u }
    }
    for (const f of [0.5, 0.28, 0.72]) {
      const mid = f * r.len
      if (mid < tw / 2 || mid + tw / 2 > r.len) continue
      const a = at(mid - tw / 2),
        b = at(mid + tw / 2),
        p = at(mid)
      if (
        Math.hypot(a.x - b.x, a.y - b.y) < tw * 0.978 ||
        Math.hypot(p.x - (a.x + b.x) / 2, p.y - (a.y + b.y) / 2) > 3.5
      )
        continue
      const angle = b.x < a.x ? Math.atan2(a.y - b.y, a.x - b.x) : Math.atan2(b.y - a.y, b.x - a.x)
      const dx = Math.abs(a.x - b.x) / 2 + 6,
        dy = Math.abs(a.y - b.y) / 2 + 6
      if (across(p.x, p.y, dx, dy) || !room(p.x, p.y, dx + 6, dy + 6)) continue
      c.save()
      c.translate(p.x, p.y)
      c.rotate(angle)
      words(r.name, 0, 0, r.rank > 1 ? '#65707b' : '#788088', 2.8)
      c.restore()
      used.add(r.name)
      break
    }
  }
}
/** FR-56, NFR-29. Draw visible tiles and declutter labels in screen coordinates. */
export function atlas(m, stops) {
  const active = new Set()
  const CanvasGrid = L.GridLayer.extend({
    createTile(coords, done) {
      const t = document.createElement('canvas')
      t.height = t.width = 512
      const abort = new AbortController()
      t.abort = abort
      fetch(L.Util.template(source, coords), { signal: abort.signal })
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status))
          return r.arrayBuffer()
        })
        .then((b) => {
          if (abort.signal.aborted) return
          t.features = parse(b, coords)
          const c = t.getContext('2d'),
            scale = t.width / 256
          c.scale(scale, scale)
          base(c, t.features, m.getZoom(), 2 ** (m.getZoom() - coords.z))
          active.add(t)
          done(null, t)
          schedule()
        })
        .catch((e) => {
          if (!abort.signal.aborted) done(e, t)
        })
      return t
    },
  })
  const tiles = new CanvasGrid({
    maxNativeZoom: 14,
    maxZoom: 19,
    minZoom: 3,
    keepBuffer: 1,
    updateWhenIdle: true,
    attribution:
      '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  })

  const canvas = L.DomUtil.create('canvas', 'atlas-labels leaflet-zoom-hide', m.getPane('tilePane'))
  canvas.style.cssText = 'position:absolute;pointer-events:none;z-index:320'
  const arrows = L.DomUtil.create(
    'canvas',
    'atlas-arrows leaflet-zoom-hide',
    m.getPane('overlayPane'),
  )
  arrows.style.cssText = 'position:absolute;pointer-events:none;z-index:260'
  let solid = []
  function directions(w, h, dpr) {
    arrows.width = w * dpr
    arrows.height = h * dpr
    arrows.style.width = w + 'px'
    arrows.style.height = h + 'px'
    L.DomUtil.setPosition(arrows, m.containerPointToLayerPoint([0, 0]))
    const c = arrows.getContext('2d')
    c.scale(dpr, dpr)
    const pins = stops.map((s) => m.latLngToContainerPoint(s.coords))
    c.lineWidth = w < 490 ? 1.6 : 2
    c.strokeStyle = 'white'
    c.lineJoin = 'round'
    c.lineCap = 'round'
    const gap = w < 490 ? 96 : 153
    const placed = []
    for (const part of solid) {
      const pts = part.map((p) => m.latLngToContainerPoint(p))
      const segments = pts
        .slice(1)
        .map((b, i) => [pts[i], b, pts[i].distanceTo(b)])
        .filter((l) => l[2] > 14)
      for (const [a, b, len] of segments.sort((a, b) => b[2] - a[2])) {
        const n = Math.max(1, Math.floor(len / gap))
        for (let j = 1; j <= n; j++) {
          const pt = a.add(b.subtract(a).multiplyBy(j / (n + 1)))
          if (
            pt.x < 0 ||
            pt.x > w ||
            pt.y < 0 ||
            pt.y > h ||
            pins.some((p) => p.distanceTo(pt) < 36) ||
            placed.some((p) => p.distanceTo(pt) < gap)
          )
            continue
          placed.push(pt)
          c.save()
          c.translate(pt.x, pt.y)
          c.rotate(Math.atan2(b.y - a.y, b.x - a.x))
          const k = w < 490 ? 2.3 : 3.6
          c.beginPath()
          c.moveTo(-k * 0.64, -k * 0.88)
          c.lineTo(k * 0.48, 0)
          c.lineTo(-k * 0.64, k * 0.88)
          c.stroke()
          c.restore()
        }
      }
    }
  }
  let raf = 0,
    selected = -1,
    paths = [],
    routeLayer = L.layerGroup().addTo(m),
    done = false,
    removed = false
  function schedule() {
    if (!raf && !removed)
      raf = requestAnimationFrame(() => {
        raf = 0
        paint()
      })
  }
  let traceStart
  function outline(lines) {
    routeLayer.clearLayers()
    paths = []
    const parts = []
    for (let i = 0; i < stops.length - 1; i++) {
      const a = stops[i].coords,
        b = stops[i + 1].coords
      const g = lines?.[i]
      if (g)
        parts.push(
          { path: [a, g[0]], dash: true },
          { path: g },
          { path: [g.at(-1), b], dash: true },
        )
      else parts.push({ path: [a, b], dash: true })
    }
    solid = parts.filter((q) => !q.dash).map((q) => q.path)
    const narrow = m.getSize().x < 490
    const legs = parts.map(() => [])
    for (const part of parts) paths.push(part.path)
    for (const [color, width] of [
      ['#ffffff', narrow ? 7 : 10],
      ['#2249ad', narrow ? 5 : 7.4],
      ['#4277ef', narrow ? 3.3 : 5.1],
    ]) {
      for (const [index, { path, dash }] of parts.entries()) {
        if (dash && color === '#2249ad') continue
        const stroke = L.polyline(path, {
          color: dash && color !== '#ffffff' ? '#2349b8' : color,
          weight: dash ? width * 0.82 : width,
          lineJoin: 'round',
          smoothFactor: 0.55,
          dashArray: dash ? '1 8' : undefined,
          lineCap: 'round',
          interactive: false,
        }).addTo(routeLayer)
        legs[index].push(stroke)
      }
    }
    if (traceStart != null) traceRoute(legs, traceStart, arrows)
  }
  function connect() {
    if (done || removed || stops.length < 2 || m.getZoom() < 14) return
    const lines = connectors(m, stops, active)
    if (lines) {
      outline(lines)
      done = lines.every(Boolean)
    }
    schedule()
  }
  function paint() {
    const rect = m.getSize(),
      w = rect.x,
      h = rect.y,
      z = m.getZoom()
    if (!z || !w || !h) return
    const dpr = Math.min(2.5, Math.max(1.5, window.devicePixelRatio || 1))
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = w * dpr
      canvas.height = h * dpr
      canvas.style.width = w + 'px'
      canvas.style.height = h + 'px'
    }
    L.DomUtil.setPosition(canvas, m.containerPointToLayerPoint([0, 0]))
    const c = canvas.getContext('2d')
    c.setTransform(dpr, 0, 0, dpr, 0, 0)
    c.clearRect(0, 0, w, h)
    const origin = m.getPixelOrigin().add(m.containerPointToLayerPoint([0, 0])),
      visible = []
    for (const t of active) {
      const tile = t.features,
        { coords } = tile
      if (coords.z !== Math.min(Math.round(z), 14)) continue
      const s = 2 ** (z - coords.z),
        ox = 256 * coords.x * s - origin.x,
        oy = 256 * coords.y * s - origin.y
      if (ox > w || oy > h || ox + 256 * s < 0 || oy + 256 * s < 0) continue
      c.save()
      c.translate(ox, oy)
      c.scale(s, s)
      c.beginPath()
      c.rect(-0.28, -0.28, 256.56, 256.56)
      c.clip()
      base(c, tile, z, s)
      c.restore()
      visible.push({ ox, oy, s, tile })
    }
    drawLabels(c, m, visible, stops, paths, selected, w, h, z)
    directions(w, h, dpr)
  }
  tiles.on('tileunload', ({ tile }) => {
    tile.abort?.abort()
    active.delete(tile)
  })
  tiles.on('load', connect)
  tiles.focus = (id) => {
    selected = id
    schedule()
  }
  tiles.route = (next, trace) => {
    traceStart = trace ? performance.now() : undefined
    stops = next
    selected = 0
    done = false
    outline()
    schedule()
    if (!tiles.isLoading()) connect()
  }
  m.on('moveend resize zoomend', schedule)
  m.once('unload', () => {
    removed = true
    cancelAnimationFrame(raf)
    for (const t of active) t.abort.abort()
    active.clear()
    canvas.remove()
    arrows.remove()
  })
  return tiles
}
