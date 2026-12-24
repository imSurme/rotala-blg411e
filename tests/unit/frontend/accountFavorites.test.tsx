/** Favorite places: the heart in the visit dialog, UI-08 and the new trip (CR-19, #173). */
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { Favorites } from '@/account/Favorites'
import { logOutEverywhere, saveSession } from '@/auth/session'
import { FavoriteButton } from '@/routes/FavoriteButton'
import type { TripPlace } from '@/trip/types'

import { fakeToken } from './fakeToken'

const place = (place_id: number, name: string, is_active = true) => ({
  place_id,
  name,
  name_en: null,
  category_code: 'museum',
  is_active,
})
const URL = '/api/v1/account/favorites'
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })

let favorites: ReturnType<typeof place>[]
let sent: { method: string; url: string; body?: string }[]
let routesAnswer: () => Response
let failChanges: boolean

beforeEach(() => {
  favorites = [place(1, 'Galata'), place(2, 'Pera')]
  sent = []
  failChanges = false
  routesAnswer = () => json(503, { detail: 'Try later' })
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      sent.push({ method, url, body: init?.body as string | undefined })
      if (url === '/api/v1/routes' && method === 'POST') return routesAnswer()
      if (!url.startsWith(URL)) return json(500, { detail: 'Unexpected' })
      const id = Number(url.slice(URL.length + 1))
      if (method !== 'GET' && failChanges) return json(404, { detail: 'Place not found' })
      if (method === 'PUT') favorites = [place(id, `Place ${id}`), ...favorites]
      if (method === 'DELETE') favorites = favorites.filter((f) => f.place_id !== id)
      return json(200, { favorites })
    }),
  )
  vi.stubGlobal('scrollTo', vi.fn())
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('the heart', () => {
  it('adds the place and takes it out again', async () => {
    const user = userEvent.setup()
    render(<FavoriteButton placeId={7} isActive />)

    await user.click(await screen.findByRole('button', { name: 'Add to favorites' }))
    await user.click(await screen.findByRole('button', { name: 'Remove from favorites' }))

    expect(await screen.findByRole('button', { name: 'Add to favorites' })).toBeInTheDocument()
    expect(sent.map(({ method, url }) => `${method} ${url}`)).toEqual([
      `GET ${URL}`,
      `PUT ${URL}/7`,
      `DELETE ${URL}/7`,
    ])
  })

  it('stays as it was and says why when the API refuses', async () => {
    const user = userEvent.setup()
    failChanges = true
    render(<FavoriteButton placeId={7} isActive />)

    await user.click(await screen.findByRole('button', { name: 'Add to favorites' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Place not found')
    expect(screen.getByRole('button', { name: 'Add to favorites' })).toBeInTheDocument()
  })

  it('offers an inactive place only for removal', async () => {
    const { unmount } = render(<FavoriteButton placeId={1} isActive={false} />)
    expect(await screen.findByRole('button', { name: 'Remove from favorites' })).toBeVisible()
    unmount()

    sent = []
    render(<FavoriteButton placeId={7} isActive={false} />)
    await waitFor(() => expect(sent).toHaveLength(1))
    await act(async () => {})
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('the list on the account page', () => {
  const show = (chosen: TripPlace[] = []) => {
    const onChoose = vi.fn()
    render(<Favorites chosen={chosen} onChoose={onChoose} onPlanTrip={vi.fn()} />)
    return onChoose
  }

  it('puts a favorite into the new trip with one click', async () => {
    const onChoose = show()
    await userEvent.click(await screen.findByRole('button', { name: 'Add to a new trip: Pera' }))
    expect(onChoose).toHaveBeenCalledWith([{ place_id: 2, name: 'Pera', name_en: null }])
  })

  it('removes a favorite', async () => {
    show()
    await userEvent.click(
      await screen.findByRole('button', { name: 'Remove from favorites: Galata' }),
    )
    await waitFor(() => expect(screen.queryByText('Galata')).not.toBeInTheDocument())
    expect(screen.getByText('Pera')).toBeInTheDocument()
  })

  it('puts the focus on the heading after a removal, not on the page (NFR-20)', async () => {
    const user = userEvent.setup()
    show([])

    await user.click(await screen.findByRole('button', { name: 'Remove from favorites: Pera' }))

    await waitFor(() => expect(screen.queryByText('Pera')).not.toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'My favorite places' })).toHaveFocus()
  })

  it('does not offer an inactive place, or an 11th one, for the trip', async () => {
    favorites = [place(1, 'Closed', false), place(2, 'Pera')]
    show(Array.from({ length: 10 }, (_, n) => ({ place_id: 100 + n, name: 'x', name_en: null })))

    expect(await screen.findByRole('button', { name: 'Add to a new trip: Pera' })).toBeDisabled()
    expect(screen.getByText('Currently not available')).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: 'Add to a new trip: Closed' }),
    ).not.toBeInTheDocument()
  })
})

describe('the new trip', () => {
  async function chooseBoth(user: ReturnType<typeof userEvent.setup>) {
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Account' }))
    await user.click(await screen.findByRole('button', { name: 'Add to a new trip: Galata' }))
    await user.click(screen.getByRole('button', { name: 'Add to a new trip: Pera' }))
    await user.click(screen.getByRole('button', { name: 'Plan a trip with 2 places' }))
  }
  const plans = () => sent.filter(({ method, url }) => method === 'POST' && url === '/api/v1/routes')

  it('shows the chosen places, sends the ones that stay and is empty after the plan', async () => {
    const user = userEvent.setup()
    await chooseBoth(user)
    await user.click(screen.getByRole('button', { name: 'Remove Galata from the trip' }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await waitFor(() => expect(plans()).toHaveLength(1))
    expect(JSON.parse(plans()[0].body!).required_place_ids).toEqual([2])
    // A refused plan keeps the place for the next try.
    expect(await screen.findByText('Try later')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove Pera from the trip' })).toBeInTheDocument()

    routesAnswer = () => json(201, {})
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await waitFor(() => expect(plans()).toHaveLength(2))
    await waitFor(() => expect(screen.queryByText('Pera')).not.toBeInTheDocument())
  })

  it("never shows one account's places to another (NFR-15)", async () => {
    await chooseBoth(userEvent.setup())
    expect(screen.getByText('Pera')).toBeInTheDocument()

    act(() => {
      logOutEverywhere()
      saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
    })

    expect(screen.queryByText('Pera')).not.toBeInTheDocument()
  })
})
