/** "Places you want to see" in the trip form, with the name search (CR-19, #274). */
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'
import { TripForm } from '@/trip/TripForm'
import type { TripPlace } from '@/trip/types'

import { fakeToken } from './fakeToken'

const match = (id: number, name: string, name_en: string | null = null) => ({
  id,
  name,
  name_en,
  district: 'Beyoğlu',
  category_code: 'museum',
})
const TOWER = match(1, 'Galata Kulesi', 'Galata Tower')
const LODGE = match(2, 'Galata Mevlevihanesi')
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })

/** Each search waits until the test answers it. */
let searches: { url: string; answer: (response: Response) => void }[]
const onSubmit = vi.fn(async () => ({ ok: false as const, fieldErrors: {}, message: 'Try later' }))

beforeEach(() => {
  searches = []
  onSubmit.mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(
      (url) => new Promise((resolve) => searches.push({ url: String(url), answer: resolve })),
    ),
  )
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.unstubAllGlobals()
  localStorage.clear()
})

function Form({ start = [] }: { start?: TripPlace[] }) {
  const [places, setPlaces] = useState(start)
  return <TripForm places={places} onPlaces={setPlaces} onSubmit={onSubmit} />
}
const field = () => screen.getByRole('textbox', { name: 'Places you want to see' })
const answer = (n: number, response: Response) => act(async () => searches[n].answer(response))
async function find(user: ReturnType<typeof userEvent.setup>, name = 'galata') {
  await user.type(field(), name)
  await user.click(screen.getByRole('button', { name: 'Search' }))
}

describe('Places you want to see', () => {
  it('finds a place by name without a route and sends it with the request', async () => {
    const user = userEvent.setup()
    render(<Form />)
    await find(user)
    expect(searches[0].url).toBe('/api/v1/places/search?q=galata')
    await answer(0, json(200, { places: [TOWER, LODGE] }))

    await user.click(screen.getByRole('button', { name: 'Add Galata Tower' }))

    expect(
      screen.getByRole('button', { name: 'Remove Galata Tower from the trip' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add Galata Tower' })).not.toBeInTheDocument()
    expect(field()).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ required_place_ids: [1] }))
  })

  it('searches on Enter and does not plan the trip', async () => {
    const user = userEvent.setup()
    render(<Form />)

    await user.type(field(), 'galata{Enter}')

    expect(searches).toHaveLength(1)
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('does nothing for an empty name', async () => {
    const user = userEvent.setup()
    render(<Form />)

    await user.type(field(), '  {Enter}')

    expect(searches).toHaveLength(0)
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('drops the answer to a name that was changed meanwhile', async () => {
    const user = userEvent.setup()
    render(<Form />)
    await find(user)
    await user.type(field(), ' kule')

    await answer(0, json(200, { places: [LODGE] }))

    expect(screen.queryByText('Galata Mevlevihanesi')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Search' })).toBeEnabled()
  })

  it('says when nothing is found and when the search fails', async () => {
    const user = userEvent.setup()
    render(<Form />)
    await find(user)
    await answer(0, json(200, { places: [] }))
    expect(screen.getByText('No place found. Try another name or an area, for example Karaköy.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Search' }))
    await answer(1, json(503, { detail: 'Try later' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Try later')
  })

  it('keeps the focus in the section when a place is removed (NFR-20)', async () => {
    const user = userEvent.setup()
    render(<Form start={[{ place_id: 1, name: 'Galata Kulesi', name_en: 'Galata Tower' }]} />)

    await user.click(screen.getByRole('button', { name: 'Remove Galata Tower from the trip' }))

    expect(field()).toHaveFocus()
  })

  it('takes ten places and says so', async () => {
    const user = userEvent.setup()
    const ten = Array.from({ length: 10 }, (_, n) => ({
      place_id: 100 + n,
      name: `Place ${n}`,
      name_en: null,
    }))
    render(<Form start={ten} />)

    await user.type(field(), 'galata')
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
    expect(screen.getByText('You can choose at most 10 places.')).toBeInTheDocument()
  })

  it('is optional and speaks Turkish', () => {
    act(() => chooseLanguage('tr'))
    render(<Form />)

    expect(screen.getByRole('textbox', { name: 'Görmek istediğin yerler' })).toBeInTheDocument()
    expect(screen.getByText(/^İsteğe bağlı\. Gezi/)).toBeInTheDocument()
  })
})
