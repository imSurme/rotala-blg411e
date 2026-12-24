/** The explanations in the language of the page (FR-24, NFR-31, CR-26). */
import { act, render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ExplanationsLoader } from '@/api/explanations'
import { getExplanations } from '@/api/explanations'
import type { StoredRoute } from '@/api/savedRoutes'
import { logOutEverywhere, saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'

import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) }))

const PALACE = 'The palace of the Ottoman sultans, for your interest in palaces.'
const LANDMARK =
  'An Ottoman landmark with İznik-tiled interiors, for your interest in historic sites.'
const PALACE_TR = 'Osmanlı padişahlarının sarayı, saraylara olan ilgin için.'
const LANDMARK_TR = 'İznik çinileriyle süslü bir Osmanlı simgesi.'
const ENGLISH: StoredRoute = { ...STORED, explanation_languages: ['en'] }

type Answer = Awaited<ReturnType<ExplanationsLoader>>
const translated = (texts: Record<string, string>, status = 'complete'): Answer =>
  ({
    ok: true,
    data: {
      language: 'tr',
      status,
      translations: Object.entries(texts).map(([original, text]) => ({ original, text })),
    },
  }) as Answer
const FAILED: Answer = { ok: false, message: 'Something went wrong', reload: false }

/** A loader whose answers the test gives one by one. */
function loader() {
  const answers: ((answer: Answer) => void)[] = []
  const load = vi.fn<ExplanationsLoader>(
    () => new Promise<Answer>((resolve) => answers.push(resolve)),
  )
  return { load, answer: (n: number, value: Answer) => act(async () => answers[n](value)) }
}

async function open(route: StoredRoute, load: ExplanationsLoader) {
  render(
    <StrictMode>
      <RouteView
        load={async () => ({ ok: true, route })}
        save={async () => ({ ok: true, route })}
        loadExplanations={load}
        onBack={() => {}}
      />
    </StrictMode>,
  )
  await screen.findByRole('heading', { level: 1, name: STORED.title! })
}
const show = (language: 'en' | 'tr') => act(async () => chooseLanguage(language))

afterEach(async () => {
  await show('en')
  localStorage.clear()
})

describe('explanations in the other language', () => {
  it('stay as written until the translation is there, and are asked for once', async () => {
    await show('tr')
    const { load, answer } = loader()
    await open(ENGLISH, load)

    expect(screen.getByText(PALACE)).toBeVisible()
    expect(load).toHaveBeenCalledTimes(1)
    expect(load).toHaveBeenCalledWith(ENGLISH, 'tr')

    await answer(0, translated({ [PALACE]: PALACE_TR, [LANDMARK]: LANDMARK_TR }))

    expect(screen.getByText(PALACE_TR)).toBeVisible()
    expect(screen.getByText(LANDMARK_TR)).toBeVisible()
    expect(screen.queryByText(PALACE)).toBeNull()
  })

  it('show that a translation is on its way, until it is there or has failed', async () => {
    const { load, answer } = loader()
    await open(ENGLISH, load)
    expect(screen.getByText(PALACE)).not.toHaveAttribute('aria-busy')

    await show('tr')
    expect(screen.getByText(PALACE)).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByText(PALACE)).toHaveClass('is-translating')
    await show('en')
    expect(screen.getByText(PALACE)).not.toHaveAttribute('aria-busy')
    await show('tr')
    expect(screen.getByText(PALACE)).toHaveAttribute('aria-busy', 'true')

    await answer(0, translated({ [PALACE]: PALACE_TR }, 'unavailable'))
    expect(screen.getByText(PALACE_TR)).not.toHaveAttribute('aria-busy')
    expect(screen.getByText(PALACE_TR)).toHaveClass('is-translated')
    expect(screen.getByText(LANDMARK)).not.toHaveAttribute('aria-busy') // stays as written

    await show('en')
    await show('tr') // asks again for the missing one
    expect(screen.getByText(LANDMARK)).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByText(PALACE_TR)).not.toHaveAttribute('aria-busy')
    await answer(1, FAILED)
    expect(screen.getByText(LANDMARK)).not.toHaveAttribute('aria-busy')
  })

  it('change with the language, and a language shown before is not asked again', async () => {
    const { load, answer } = loader()
    await open(ENGLISH, load)
    expect(load).not.toHaveBeenCalled()

    await show('tr')
    await answer(0, translated({ [PALACE]: PALACE_TR }))
    expect(screen.getByText(PALACE_TR)).toBeVisible()
    expect(screen.getByText(LANDMARK)).toBeVisible() // left out of the answer

    await show('en')
    expect(screen.getByText(PALACE)).toBeVisible()
    await show('tr')
    expect(screen.getByText(PALACE_TR)).toBeVisible()
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('stay as written after a failure, which the traveler can ignore', async () => {
    await show('tr')
    const { load, answer } = loader()
    await open(ENGLISH, load)
    await answer(0, FAILED)

    expect(screen.getByText(PALACE)).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(load).toHaveBeenCalledTimes(1) // no loop

    await show('en')
    await show('tr')
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('that arrive after the language was changed again are not shown in it', async () => {
    const { load, answer } = loader()
    await open(ENGLISH, load)
    await show('tr')
    await show('en')

    await answer(0, translated({ [PALACE]: PALACE_TR }))

    expect(screen.getByText(PALACE)).toBeVisible()
    await show('tr')
    expect(screen.getByText(PALACE_TR)).toBeVisible()
    expect(load).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['in the language of the page', ['tr'] as const],
    ['without a language', [] as const],
    ['of an API that does not name it', undefined],
  ])('are not asked for on a route %s', async (_, languages) => {
    await show('tr')
    const { load } = loader()
    await open({ ...STORED, explanation_languages: languages && [...languages] }, load)

    expect(load).not.toHaveBeenCalled()
    expect(screen.getByText(PALACE)).toBeVisible()
  })

  it('are asked for when only some of them are in the other language', async () => {
    const { load } = loader()
    await open({ ...STORED, explanation_languages: ['en', 'tr'] }, load)

    await waitFor(() => expect(load).toHaveBeenCalledWith(expect.anything(), 'en'))
  })
})

describe('getExplanations', () => {
  const fetchMock = vi.fn<typeof fetch>()
  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
    saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
  })
  afterEach(() => {
    logOutEverywhere()
    vi.unstubAllGlobals()
  })

  it('sends the language and gives the translations', async () => {
    const data = { language: 'tr', status: 'complete', translations: [] }
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(data)))

    expect(await getExplanations(STORED, 'tr')).toEqual({ ok: true, data })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}/explanations`)
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe('{"language":"tr"}')
  })

  it('refuses an answer it cannot read', async () => {
    fetchMock.mockResolvedValueOnce(new Response('{"translations": [{"original": 1}]}'))

    expect(await getExplanations(STORED, 'tr')).toMatchObject({ ok: false })
  })
})
