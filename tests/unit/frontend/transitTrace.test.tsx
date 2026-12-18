/**
 * The revised route is traced on the map after a change also when the day is drawn leg by leg
 * (FR-56, NFR-20; #219 review, Celil 11, Hikmet 1). `DayMap` always passes `legs`, so the leg
 * drawing must trace the new legs itself; before this fix only the single blue line did.
 */
import { render } from '@testing-library/react'
import type { Polyline } from 'leaflet'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { dayPoints, type LatLon, type MapPoints } from '@/routes/mapPoints'
import { RouteMap, type MapLeg } from '@/routes/RouteMap'

import { STORED } from './storedRoute'

const traced = vi.hoisted(() => [] as Polyline[])
vi.mock('@/motion/traceRoute', () => ({ traceRoute: (line: Polyline) => traced.push(line) }))

afterEach(() => {
  traced.length = 0
})

/** The legs through `visits` in order, as `DayMap` builds them without suggestions. */
function legsOf(points: MapPoints): MapLeg[] {
  const ends = points.visits.map((v) => [v.lat, v.lon] as LatLon)
  return points.visits
    .slice(1)
    .map((visit, i) => ({
      visit: visit.id,
      label: 'Walk',
      mode: 'walking',
      from: ends[i],
      to: ends[i + 1],
    }))
}

/** Day 1 of the stored route without its second visit, as after a removal. */
function withoutSecond(points: MapPoints): MapPoints {
  const visits = points.visits.filter((_, i) => i !== 1).map((v, i) => ({ ...v, number: i + 1 }))
  return { ...points, visits, line: visits.map((v) => [v.lat, v.lon] as LatLon) }
}

const ends = (line: Polyline) =>
  JSON.stringify((line.getLatLngs() as { lat: number; lng: number }[]).map((p) => [p.lat, p.lng]))

describe('RouteMap traces the revised day drawn leg by leg', () => {
  it('traces the new leg after a visit is removed', () => {
    const before = dayPoints(STORED, 1)
    const after = withoutSecond(before)
    const { rerender } = render(
      <RouteMap points={before} label="Map of day 1" legs={legsOf(before)} />,
    )
    expect(traced).toEqual([])

    rerender(<RouteMap points={after} label="Map of day 1" legs={legsOf(after)} />)

    // The leg that did not exist before: from the first visit straight to the old third one.
    const [first, third] = after.visits
    const joined = JSON.stringify([
      [first.lat, first.lon],
      [third.lat, third.lon],
    ])
    expect(traced.map(ends)).toContain(joined)
  })

  it('traces nothing when only the suggestions arrive and the day stays the same', () => {
    const points = dayPoints(STORED, 1)
    const legs = legsOf(points)
    const { rerender } = render(<RouteMap points={points} label="Map of day 1" legs={legs} />)

    rerender(
      <RouteMap
        points={points}
        label="Map of day 1"
        legs={legs.map((leg) => ({ ...leg, label: 'Public transport ~10 min' }))}
      />,
    )

    expect(traced).toEqual([])
  })
})
