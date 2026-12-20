/**
 * FR-41 (Q-37): a required place left out of the timeline is named by its warning's `place_id`
 * (validation.feature @FR-41: "she is told that "Museum B" is currently not available").
 */
import { act, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RouteResult, StoredRoute } from '@/api/savedRoutes'
import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'
import { warningText } from '@/routes/warnings'

import { STORED } from './storedRoute'

vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))

afterEach(() => {
  vi.restoreAllMocks()
  act(() => chooseLanguage('en'))
})

const LEFT_OUT: StoredRoute = {
  ...STORED,
  route: {
    ...STORED.route,
    warnings: [
      ...(STORED.route.warnings ?? []),
      { code: 'REQUIRED_PLACE_INACTIVE', day: null, position: null, place_id: 91 },
      { code: 'REQUIRED_PLACE_CLOSED', day: null, position: null, place_id: 92 },
    ],
  },
  places: {
    ...STORED.places,
    '91': { ...STORED.places['13'], name: 'Müze B', name_en: 'Museum B', is_active: false },
    '92': { ...STORED.places['13'], name: 'Pera Müzesi', name_en: 'Pera Museum' },
  },
}

function show(route: StoredRoute) {
  const load = vi.fn<() => Promise<RouteResult>>().mockResolvedValue({ ok: true, route })
  render(<RouteView load={load} save={vi.fn()} onBack={vi.fn()} />)
}

describe('a required place left out of the timeline', () => {
  it('is named with its reason on the route', async () => {
    show(LEFT_OUT)

    expect(await screen.findByText('Museum B is currently not available')).toBeInTheDocument()
    expect(screen.getByText('Pera Museum is closed on every day of your trip')).toBeInTheDocument()
  })

  it('is named in Turkish', async () => {
    act(() => chooseLanguage('tr'))
    show(LEFT_OUT)

    expect(await screen.findByText('Müze B şu anda kullanılamıyor')).toBeInTheDocument()
    expect(screen.getByText('Pera Müzesi gezinin her günü kapalı')).toBeInTheDocument()
  })

  it('has a text of its own without a name', () => {
    expect(warningText({ code: 'REQUIRED_PLACE_NOT_SCHEDULED' })).toBe(
      'A place you added could not be fitted into the route',
    )
    expect(warningText({ code: 'REQUIRED_PLACE_NOT_SCHEDULED' }, { placeName: 'Kız Kulesi' })).toBe(
      'Kız Kulesi could not be fitted into the route',
    )
  })
})
