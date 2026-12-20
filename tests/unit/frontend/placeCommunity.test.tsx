import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { saveSession, logOutEverywhere } from '@/auth/session'
import { FavoritesPage } from '@/routes/FavoritesPage'
import { PlaceCommunity } from '@/routes/PlaceCommunity'
import { fakeToken } from './fakeToken'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('PlaceCommunity (reviews & favorites)', () => {
  beforeEach(() => {
    saveSession(fakeToken('u-1'), 3600, 'traveler@example.com')
  })

  afterEach(() => {
    logOutEverywhere()
    vi.restoreAllMocks()
  })

  it('shows average rating, renders markup as plain text, and toggles favorites', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/42/reviews/me') && method === 'GET') {
        return jsonResponse({ place_id: 42, review: null })
      }
      if (url.includes('/places/42/reviews') && method === 'GET') {
        return jsonResponse({
          place_id: 42,
          place_name: 'Pierre Loti Tepesi',
          place_name_en: 'Pierre Loti Hill',
          review_count: 2,
          average_rating: 4.5,
          reviews: [
            {
              id: 2,
              author_label: 'Traveler',
              rating: 5,
              comment: '<b>Great view</b>',
              created_at: '2026-12-19T10:00:00Z',
              updated_at: '2026-12-19T10:00:00Z',
            },
            {
              id: 1,
              author_label: 'Traveler',
              rating: 4,
              comment: null,
              created_at: '2026-12-19T09:00:00Z',
              updated_at: '2026-12-19T09:00:00Z',
            },
          ],
        })
      }
      if (url.endsWith('/api/v1/favorites') && method === 'GET') {
        return jsonResponse({ favorites: [] })
      }
      if (url.endsWith('/api/v1/favorites/42') && method === 'PUT') {
        return jsonResponse({ place_id: 42, is_favorite: true })
      }
      return jsonResponse({ detail: 'Unexpected' }, 500)
    })

    const user = userEvent.setup()
    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByText(/4\.5 · 2 reviews/i)).toBeInTheDocument()
    const body = screen.getByText('<b>Great view</b>')
    expect(body.querySelector('b')).toBeNull()

    const favButton = screen.getByRole('button', { name: /add to favorites/i })
    await user.click(favButton)
    await waitFor(() => expect(favButton).toHaveAttribute('aria-pressed', 'true'))
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/favorites/42'),
      expect.objectContaining({ method: 'PUT' }),
    )
  })

  it('preserves unsent review text when submission fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/42/reviews/me') && method === 'GET') {
        return jsonResponse({ place_id: 42, review: null })
      }
      if (url.includes('/places/42/reviews/me') && method === 'PUT') {
        return jsonResponse({ detail: 'Service unavailable' }, 503)
      }
      if (url.includes('/places/42/reviews') && method === 'GET') {
        return jsonResponse({
          place_id: 42,
          place_name: 'Pierre Loti',
          place_name_en: 'Pierre Loti Hill',
          review_count: 0,
          average_rating: null,
          reviews: [],
        })
      }
      if (url.endsWith('/api/v1/favorites') && method === 'GET') {
        return jsonResponse({ favorites: [] })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByText(/no reviews yet/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '5 stars' }))
    const box = screen.getByRole('textbox')
    await user.type(box, 'Keep this draft text')
    await user.click(screen.getByRole('button', { name: /post review/i }))

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(box).toHaveValue('Keep this draft text')
  })

  it('lists and removes saved favorites on FavoritesPage', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.endsWith('/api/v1/favorites') && method === 'GET') {
        return jsonResponse({
          favorites: [
            {
              place_id: 7,
              name: 'Galata Kulesi',
              name_en: 'Galata Tower',
              category_code: 'viewpoint',
              description: 'Historic tower',
              lat: 41.0256,
              lon: 28.9744,
              created_at: '2026-12-19T10:00:00Z',
            },
          ],
        })
      }
      if (url.endsWith('/api/v1/favorites/7') && method === 'DELETE') {
        return jsonResponse({ place_id: 7, is_favorite: false })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    render(<FavoritesPage />)

    expect(await screen.findByText('Galata Tower')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /remove from favorites/i }))
    expect(await screen.findByText(/no favorite places yet/i)).toBeInTheDocument()
  })

  it('disables review form when GET /reviews/me fails so an old review cannot be overwritten', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/42/reviews/me') && method === 'GET') {
        return jsonResponse({ detail: 'Service unavailable' }, 503)
      }
      if (url.includes('/places/42/reviews') && method === 'GET') {
        return jsonResponse({
          place_id: 42,
          place_name: 'Pierre Loti',
          place_name_en: 'Pierre Loti Hill',
          review_count: 1,
          average_rating: 4.5,
          reviews: [
            {
              id: 1,
              author_label: 'Traveler',
              rating: 5,
              comment: 'Existing',
              created_at: '2026-12-19T10:00:00Z',
              updated_at: '2026-12-19T10:00:00Z',
            },
          ],
        })
      }
      if (url.endsWith('/api/v1/favorites') && method === 'GET') {
        return jsonResponse({ detail: 'Service unavailable' }, 503)
      }
      return jsonResponse({}, 404)
    })

    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByRole('button', { name: /post review/i })).toBeDisabled()
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(screen.getByRole('button', { name: /add to favorites/i })).toBeDisabled()
    expect(screen.getByRole('img', { name: '5 stars' })).toBeInTheDocument()
  })

  it('loads additional reviews with Show more when review_count exceeds the first page', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/42/reviews/me') && method === 'GET') {
        return jsonResponse({ place_id: 42, review: null })
      }
      if (url.includes('/places/42/reviews') && method === 'GET') {
        const isPage2 = url.includes('offset=1')
        return jsonResponse({
          place_id: 42,
          place_name: 'Pierre Loti',
          place_name_en: 'Pierre Loti Hill',
          review_count: 2,
          average_rating: 4.5,
          reviews: [
            {
              id: isPage2 ? 1 : 2,
              author_label: 'Traveler',
              rating: isPage2 ? 4 : 5,
              comment: isPage2 ? 'Older review' : 'Newer review',
              created_at: isPage2 ? '2026-12-18T10:00:00Z' : '2026-12-19T10:00:00Z',
              updated_at: isPage2 ? '2026-12-18T10:00:00Z' : '2026-12-19T10:00:00Z',
            },
          ],
        })
      }
      if (url.endsWith('/api/v1/favorites') && method === 'GET') {
        return jsonResponse({ favorites: [] })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByText('Newer review')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /show more/i }))
    expect(await screen.findByText('Older review')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('offset=1'), expect.anything())
  })
})
