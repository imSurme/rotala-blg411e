/**
 * FR-41 (Q-37): a required place left out of the timeline is named by its warning's `place_id`
 * (validation.feature @FR-41: "she is told that "Museum B" is currently not available").
 */
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RouteResult, StoredRoute } from '@/api/savedRoutes'
import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'
import { AddVisit } from '@/routes/VisitDialogs'
import { warningText } from '@/routes/warnings'

import { STORED } from './storedRoute'

vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) })) // tested in streetPaths.test.tsx
const searchPlaces = vi.hoisted(() => vi.fn())
vi.mock('@/api/visits', async (original) => ({
  ...(await original<typeof import('@/api/visits')>()),
  searchPlaces,
}))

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

  // Review of #236: the place is in `places` for its name, but it is not visited (FR-52).
  it('can be found and added by hand, unlike a visited place', async () => {
    const found = (id: number, name: string) => ({
      id,
      name,
      name_en: null,
      district: 'Beyoğlu',
      category_code: 'museum',
    })
    searchPlaces.mockResolvedValue({
      ok: true,
      data: { places: [found(92, 'Pera Museum'), found(13, 'Visited Museum')] },
    })
    const add = vi.fn()
    const user = userEvent.setup()
    render(
      <AddVisit
        route={LEFT_OUT}
        day={1}
        close={vi.fn()}
        reload={vi.fn()}
        onSearch={vi.fn()}
        add={add}
        busy={false}
        query="museum"
      />,
    )

    await user.click(screen.getByRole('button', { name: 'Search' }))
    await user.click(await screen.findByRole('button', { name: /Pera Museum/ }))

    expect(add).toHaveBeenCalledWith(92, 1)
    expect(screen.queryByText('Visited Museum')).not.toBeInTheDocument()
  })
})
