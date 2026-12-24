/** The traveler's own reviews on the account page, UI-08 (CR-19, FR-67). */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { MyReviews } from '@/account/MyReviews'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'

import { fakeToken } from './fakeToken'

const TOWER = {
  place_id: 7,
  name: 'Galata Kulesi',
  name_en: 'Galata Tower',
  is_active: true,
  rating: 4,
  comment: 'Go early',
  updated_at: '2026-12-20T10:00:00Z',
}
const CLOSED = { ...TOWER, place_id: 8, name: 'Kapanan Müze', name_en: null, is_active: false }
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let answer: (method: string, url: string) => Response
let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
const sent = (method: string) => fetchMock.mock.calls.filter(([, init]) => init?.method === method)

beforeEach(() => {
  answer = () => json(500, { detail: 'Unexpected' })
  fetchMock = vi.fn<typeof fetch>(async (url, init) =>
    init?.method === 'GET'
      ? json(200, { reviews: [TOWER, CLOSED] })
      : answer(init!.method!, String(url)),
  )
  vi.stubGlobal('fetch', fetchMock)
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.unstubAllGlobals()
  localStorage.clear()
})

async function row(name: string) {
  return (await screen.findByRole('heading', { name })).closest('li')!
}

describe('MyReviews', () => {
  it('lists the places with my rating and text', async () => {
    render(<MyReviews />)

    const tower = within(await row('Galata Tower'))
    expect(tower.getByRole('img', { name: '4 stars' })).toBeInTheDocument()
    expect(tower.getByText('Go early')).toBeInTheDocument()
  })

  it('changes a review and puts the focus back on Edit', async () => {
    const user = userEvent.setup()
    render(<MyReviews />)
    const tower = within(await row('Galata Tower'))
    answer = () =>
      json(200, {
        place_id: 7,
        review_count: 1,
        average_rating: 2,
        review: { id: 1, rating: 2, comment: 'Crowded', created_at: '', updated_at: '' },
      })

    await user.click(tower.getByRole('button', { name: 'Edit your review of Galata Tower' }))
    await user.click(tower.getByRole('button', { name: '2 stars' }))
    await user.clear(tower.getByRole('textbox'))
    await user.type(tower.getByRole('textbox'), ' Crowded ')
    await user.click(tower.getByRole('button', { name: 'Save' }))

    expect(await tower.findByText('Crowded')).toBeInTheDocument()
    expect(tower.getByRole('img', { name: '2 stars' })).toBeInTheDocument()
    expect(tower.getByRole('button', { name: /^Edit/ })).toHaveFocus()
    const [url, init] = sent('PUT')[0]
    expect(url).toBe('/api/v1/places/7/reviews/me')
    expect(JSON.parse(String(init?.body))).toEqual({ rating: 2, comment: 'Crowded' })
  })

  it('keeps the form and what was typed when saving fails', async () => {
    const user = userEvent.setup()
    render(<MyReviews />)
    const tower = within(await row('Galata Tower'))

    await user.click(tower.getByRole('button', { name: /^Edit/ }))
    await user.type(tower.getByRole('textbox'), '!')
    await user.click(tower.getByRole('button', { name: 'Save' }))

    expect(await tower.findByRole('alert')).toBeInTheDocument()
    expect(tower.getByRole('textbox')).toHaveValue('Go early!')
  })

  it.each([200, 404])('deletes a review only after a confirmation (%i)', async (status) => {
    const user = userEvent.setup()
    render(<MyReviews />)
    const tower = within(await row('Galata Tower'))
    answer = () => json(status, { place_id: 7, review_count: 0, average_rating: null })

    await user.click(tower.getByRole('button', { name: 'Delete your review of Galata Tower' }))
    expect(sent('DELETE')).toHaveLength(0)
    expect(tower.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    await user.click(tower.getByRole('button', { name: 'Delete review' }))

    await vi.waitFor(() =>
      expect(screen.queryByRole('heading', { name: 'Galata Tower' })).not.toBeInTheDocument(),
    )
    expect(sent('DELETE')).toHaveLength(1)
  })

  it('puts the focus on the heading after a deletion, not on the page (NFR-20)', async () => {
    const user = userEvent.setup()
    answer = () => json(200, { place_id: 7, average_rating: null, review_count: 0 })
    render(<MyReviews />)

    await user.click(await screen.findByRole('button', { name: 'Delete your review of Galata Tower' }))
    await user.click(screen.getByRole('button', { name: 'Delete review' }))

    await waitFor(() => expect(screen.queryByText('Galata Tower')).not.toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'My reviews' })).toHaveFocus()
  })

  it('offers only the deletion for a place that is no longer active (Q-98 f)', async () => {
    render(<MyReviews />)
    const closed = within(await row('Kapanan Müze'))

    expect(closed.queryByRole('button', { name: /^Edit/ })).not.toBeInTheDocument()
    expect(closed.getByRole('button', { name: /^Delete/ })).toBeInTheDocument()
    expect(closed.getByText(/no longer active/)).toBeInTheDocument()
  })

  it('says how to review when there is none, in Turkish', async () => {
    fetchMock.mockResolvedValue(json(200, { reviews: [] }))
    act(() => chooseLanguage('tr'))
    render(<MyReviews />)

    expect(await screen.findByText(/^Henüz bir yeri değerlendirmedin/)).toBeInTheDocument()
  })
})
