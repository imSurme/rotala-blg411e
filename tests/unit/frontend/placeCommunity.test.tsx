import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { logOutEverywhere, saveSession } from '@/auth/session'
import { PlaceCommunity } from '@/routes/PlaceCommunity'
import { fakeToken } from './fakeToken'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('PlaceCommunity (reviews, #173)', () => {
  beforeEach(() => {
    saveSession(fakeToken('u-1'), 3600, 'traveler@example.com')
  })

  afterEach(() => {
    logOutEverywhere()
    vi.restoreAllMocks()
  })

  it('shows average rating, renders markup as plain text, and includes accessible star roles', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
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
      return jsonResponse({ detail: 'Unexpected' }, 500)
    })

    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByText(/4\.5 · 2 reviews/i)).toBeInTheDocument()
    const body = screen.getByText('<b>Great view</b>')
    expect(body.querySelector('b')).toBeNull()
    expect(screen.getByRole('img', { name: '5 stars' })).toBeInTheDocument()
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
      return jsonResponse({}, 404)
    })

    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByRole('button', { name: /post review/i })).toBeDisabled()
    expect(screen.getByRole('textbox')).toBeDisabled()
  })

  it('shows only own review with Delete review on a deactivated place (Q-96 f)', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/99/reviews/me') && method === 'GET') {
        return jsonResponse({
          place_id: 99,
          review: {
            id: 12,
            author_label: 'Traveler',
            rating: 4,
            comment: 'Old visit',
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:00:00Z',
          },
        })
      }
      if (url.includes('/places/99/reviews/me') && method === 'DELETE') {
        return jsonResponse({ place_id: 99, review_count: 0, average_rating: null })
      }
      return jsonResponse({ detail: 'Place not found' }, 404)
    })

    const user = userEvent.setup()
    render(<PlaceCommunity placeId={99} isActive={false} />)

    expect(await screen.findByText('Old visit')).toBeInTheDocument()
    expect(screen.queryByRole('textbox')).toBeNull()
    await user.click(screen.getByRole('button', { name: /delete review/i }))
    expect(await screen.findByText(/your review has been deleted/i)).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringMatching(/\/places\/99\/reviews\?/),
      expect.anything(),
    )
  })

  it('loads additional reviews with Show more and hides it once fewer than 20 items return', async () => {
    const page1 = Array.from({ length: 20 }, (_, i) => ({
      id: 21 - i,
      author_label: 'Traveler',
      rating: 5,
      comment: `Review ${21 - i}`,
      created_at: '2026-12-19T10:00:00Z',
      updated_at: '2026-12-19T10:00:00Z',
    }))
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/places/42/reviews/me') && method === 'GET') {
        return jsonResponse({ place_id: 42, review: null })
      }
      if (url.includes('/places/42/reviews') && method === 'GET') {
        const isPage2 = url.includes('offset=20')
        return jsonResponse({
          place_id: 42,
          place_name: 'Pierre Loti',
          place_name_en: 'Pierre Loti Hill',
          review_count: 25,
          average_rating: 4.5,
          reviews: isPage2
            ? [
                {
                  id: 1,
                  author_label: 'Traveler',
                  rating: 4,
                  comment: 'Oldest review',
                  created_at: '2026-12-18T10:00:00Z',
                  updated_at: '2026-12-18T10:00:00Z',
                },
              ]
            : page1,
        })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    render(<PlaceCommunity placeId={42} />)

    expect(await screen.findByText('Review 21')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /show more/i }))
    expect(await screen.findByText('Oldest review')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /show more/i })).toBeNull()
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('offset=20'), expect.anything())
  })
})
