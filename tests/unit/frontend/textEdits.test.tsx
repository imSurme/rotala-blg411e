/**
 * Editing a route with a sentence: the client and the texts of `POST /routes/{id}/text-edits`
 * (contract in #149, backend/app/schemas/text_edit.py). Tests FR-44 to FR-49, FR-63, NFR-04 and
 * BR-13; natural_language_editing.feature (@SC-02).
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { editByText, type TextEditResult } from '@/api/textEdits'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'
import { changeText, noticeText, rejectionText, supportedText } from '@/routes/textEditCopy'
import { TextEditor, type TextEditClient } from '@/routes/TextEditor'

import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

const NEXT = { ...STORED, version: STORED.version + 1 }
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
})
afterEach(() => {
  vi.unstubAllGlobals()
  chooseLanguage('en')
  localStorage.clear()
})

describe('editByText, the request', () => {
  it('sends exactly the version, the sentence and the language (FR-44, FR-63)', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { status: 'unchanged', notices: [] }))

    await editByText(STORED, { text: 'No museums' })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}/text-edits`)
    expect(init?.method).toBe('POST')
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${fakeToken('caner-id')}`)
    expect(JSON.parse(String(init?.body))).toStrictEqual({
      version: STORED.version,
      text: 'No museums',
      language: 'en',
    })
  })

  it('sends the chosen language for questions and explanations (FR-49, NFR-31)', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { status: 'unchanged', notices: [] }))
    chooseLanguage('tr')

    await editByText(STORED, { text: 'Müze olmasın' })

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).language).toBe('tr')
  })

  it('sends an answer as the text, with the first request and the question (Q-62)', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { status: 'unchanged', notices: [] }))

    await editByText(STORED, {
      text: 'Day 2',
      clarification: { original_request: 'Add a museum', question: 'Which day?' },
    })

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toStrictEqual({
      version: STORED.version,
      text: 'Day 2',
      clarification: { original_request: 'Add a museum', question: 'Which day?' },
      language: 'en',
    })
  })
})

describe('editByText, the answer', () => {
  it.each<TextEditResult>([
    {
      status: 'applied',
      route: NEXT,
      changes: [{ type: 'set_budget', budget_try: '8000.00' }],
      notices: [],
    },
    { status: 'unchanged', notices: [{ code: 'place_not_in_route', place_name: 'Pera Museum' }] },
    { status: 'clarification', reason: 'llm', question: 'Which day?', options: [] },
    {
      status: 'rejected',
      reason: 'unknown_place',
      place_name: 'Atlantis',
      supported_changes: ['add_place'],
    },
  ])('gives back a "$status" answer as it is', async (answer) => {
    fetchMock.mockResolvedValueOnce(json(200, answer))
    expect(await editByText(STORED, { text: 'x' })).toEqual({ ok: true, data: answer })
  })

  it.each([
    ['an old version of the route', { status: 'applied', route: STORED, changes: [], notices: [] }],
    [
      'another route',
      { status: 'applied', route: { ...NEXT, id: 'other' }, changes: [], notices: [] },
    ],
    ['no notices', { status: 'unchanged' }],
    ['no question', { status: 'clarification', options: [] }],
    ['an unknown status', { status: 'queued' }],
  ])('takes %s for a failure, never for an edit', async (_, answer) => {
    fetchMock.mockResolvedValueOnce(json(200, answer))
    expect(await editByText(STORED, { text: 'x' })).toMatchObject({ ok: false })
  })

  it.each([
    [404, 'Route not found', true],
    [409, 'This route was changed elsewhere. Reload it to see the latest version.', true],
    [429, 'You have used your 20 text edits today.', false],
    [503, 'Text editing is not available right now. Manual editing still works.', false],
  ])(
    'shows the detail of a %i, with Reload only for a stale route',
    async (status, detail, reload) => {
      fetchMock.mockResolvedValueOnce(json(status, { detail }))
      expect(await editByText(STORED, { text: 'x' })).toMatchObject({
        ok: false,
        message: detail,
        reload,
      })
    },
  )

  it('shows the field message of a 422', async () => {
    fetchMock.mockResolvedValueOnce(
      json(422, { detail: [{ loc: ['body', 'text'], msg: 'Enter what to change' }] }),
    )
    expect(await editByText(STORED, { text: ' ' })).toMatchObject({
      ok: false,
      message: 'Enter what to change',
    })
  })
})

describe('the texts of the codes (FR-48, FR-46)', () => {
  it.each([
    [{ type: 'set_budget', budget_try: '8000.00' }, 'Budget set to ₺8,000.'],
    [{ type: 'set_day_count', day_count: 1 }, 'The trip is now 1 day.'],
    [{ type: 'set_day_count', day_count: 3 }, 'The trip is now 3 days.'],
    [{ type: 'set_category_weight', category: 'museum', weight: 2 }, 'More museums.'],
    [
      { type: 'set_category_weight', category: 'museum', weight: 1 },
      'The usual number of museums.',
    ],
    [{ type: 'set_category_weight', category: 'museum', weight: 0 }, 'No museums.'],
    [
      { type: 'set_category_weight', category: 'place_of_worship', weight: 0 },
      'No places of worship.',
    ],
    [{ type: 'set_max_walking', minutes: 10 }, 'Walks of at most 10 minutes.'],
    [
      { type: 'add_place', place_id: 3, place_name: 'Pera Museum', day: 2 },
      'Pera Museum added to day 2.',
    ],
    [{ type: 'remove_place', place_id: 11, place_name: 'Galata Tower' }, 'Galata Tower removed.'],
  ] as const)('change %o', (change, text) => {
    expect(changeText(change)).toBe(text)
  })

  it.each([
    [{ code: 'walking_limit_ignored', minutes: 40 }, /40 minutes.*20/],
    [{ code: 'place_already_in_route', place_name: 'Pera' }, /Pera is already in your route/],
    [{ code: 'place_not_in_route', place_name: 'Pera' }, /Pera is not in your route/],
    [{ code: 'category_not_an_interest', category: 'park' }, /Parks are not one of your interests/],
    [{ code: 'last_visit_of_day', place_name: 'Pera', day: 2 }, /Pera is the only visit of day 2/],
    [{ code: 'day_full', day: 2 }, /Day 2 is full/],
    [{ code: 'route_full' }, /Every day is full/],
    [{ code: 'required_place_unavailable', place_name: 'Pera' }, /Pera is a place you asked for/],
    [{ code: 'day_does_not_fit', day: 2 }, /Day 2 would be too long/],
    [{ code: 'gaps_not_filled' }, /free time/],
    [{ code: 'too_few_places' }, /not enough places/i],
    [{ code: 'required_places_do_not_fit' }, /more places than the days can hold/],
    [
      { code: 'place_moved_to_another_day', place_name: 'Pera', day: 3 },
      /Pera .* is now planned on day 3/,
    ],
  ] as const)('notice %o', (notice, text) => {
    expect(noticeText(notice)).toMatch(text)
    expect(noticeText(notice)).not.toContain('_')
    // A name or day the API could not give leaves a readable sentence.
    expect(noticeText({ code: notice.code })).not.toMatch(/_|null|undefined/)
  })

  it.each([
    ['unsupported', /not supported/],
    ['not_understood', /did not understand/],
    ['unknown_place', /No place called “Pera”/],
    ['ambiguous_place', /Several places match “Pera”/],
    ['days_out_of_range', /1 to 7 days/],
  ] as const)('rejection %s', (reason, text) => {
    const answer = {
      status: 'rejected' as const,
      reason,
      place_name: 'Pera',
      supported_changes: [],
    }
    expect(rejectionText(answer)).toMatch(text)
    expect(rejectionText({ ...answer, place_name: null })).not.toMatch(/_|null|undefined/)
  })

  it('names the supported changes and never shows a code it does not know', () => {
    expect(
      supportedText([
        'set_budget',
        'set_day_count',
        'set_category_weight',
        'set_max_walking',
        'add_place',
        'remove_place',
      ]),
    ).toBe(
      'the budget, the number of days, more or fewer of a kind of place, the walking limit, adding a place, removing a place',
    )
    const later = 'set_hotel' as 'set_budget'
    expect(supportedText([later])).not.toContain('_')
    expect(changeText({ type: later })).not.toContain('_')
    expect(noticeText({ code: 'new_notice' as 'day_full' })).not.toContain('_')
    expect(
      rejectionText({
        status: 'rejected',
        reason: 'new_reason' as 'unsupported',
        supported_changes: [],
      }),
    ).not.toContain('_')
  })
})

describe('TextEditor with each answer', () => {
  function show(submit: TextEditClient) {
    const onApply = vi.fn()
    const onFindPlace = vi.fn()
    const onReload = vi.fn()
    render(
      <TextEditor
        route={STORED}
        submit={submit}
        onApply={onApply}
        onFindPlace={onFindPlace}
        onReload={onReload}
      />,
    )
    return { user: userEvent.setup(), onApply, onFindPlace, onReload }
  }
  const send = async (user: ReturnType<typeof userEvent.setup>, text: string) => {
    await user.type(screen.getByRole('textbox'), text)
    await user.click(screen.getByRole('button', { name: 'Apply change' }))
  }

  it('lists the changes and the notices of an applied edit (FR-48)', async () => {
    const { user, onApply } = show(async () => ({
      ok: true,
      data: {
        status: 'applied',
        route: NEXT,
        changes: [
          { type: 'set_budget', budget_try: '2600.00' },
          { type: 'remove_place', place_id: 21, place_name: 'Galata Kulesi' },
        ],
        notices: [{ code: 'gaps_not_filled' }],
      },
    }))
    await send(user, 'Lower the budget to 2600 TL and remove Galata Tower')

    expect(onApply).toHaveBeenCalledExactlyOnceWith(NEXT)
    const status = await screen.findByRole('status')
    expect(status).toHaveTextContent('Budget set to ₺2,600.')
    expect(status).toHaveTextContent('Galata Kulesi removed.')
    expect(status).toHaveTextContent('free time')
    expect(screen.getByRole('textbox')).toHaveValue('')
  })

  it('says why nothing changed and keeps the sentence (BR-13)', async () => {
    const { user, onApply } = show(async () => ({
      ok: true,
      data: { status: 'unchanged', notices: [{ code: 'place_not_in_route', place_name: 'Pera' }] },
    }))
    await send(user, 'Remove Pera')

    expect(await screen.findByRole('status')).toHaveTextContent('Pera is not in your route')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(onApply).not.toHaveBeenCalled()
    expect(screen.getByRole('textbox')).toHaveValue('Remove Pera')
  })

  it('answers a question without options by typing (FR-46, UC-05 A1)', async () => {
    const submit = vi
      .fn<TextEditClient>()
      .mockResolvedValueOnce({
        ok: true,
        data: { status: 'clarification', reason: 'llm', question: 'Which museum?', options: [] },
      })
      .mockResolvedValueOnce({ ok: true, data: { status: 'unchanged', notices: [] } })
    const { user } = show(submit)
    await send(user, 'Add a museum')
    expect(await screen.findByText('Which museum?')).toBeVisible()
    await send(user, 'Pera Museum')

    expect(submit).toHaveBeenLastCalledWith(STORED, {
      text: 'Pera Museum',
      clarification: { original_request: 'Add a museum', question: 'Which museum?' },
    })
  })

  it('offers the place search for a place it cannot name, with the supported changes (FR-46)', async () => {
    const { user, onApply, onFindPlace } = show(async () => ({
      ok: true,
      data: {
        status: 'rejected',
        reason: 'unknown_place',
        place_name: 'Atlantis',
        supported_changes: ['set_budget', 'add_place'],
      },
    }))
    await send(user, 'Add Atlantis')

    const answer = await screen.findByRole('status')
    expect(answer).toHaveTextContent('No place called “Atlantis”')
    expect(answer).toHaveTextContent('You can change: the budget, adding a place.')
    await user.click(screen.getByRole('button', { name: 'Search for a place' }))
    expect(onFindPlace).toHaveBeenCalledExactlyOnceWith('Atlantis')
    expect(onApply).not.toHaveBeenCalled()
  })

  it('offers no place search when the request is about something else', async () => {
    const { user } = show(async () => ({
      ok: true,
      data: { status: 'rejected', reason: 'unsupported', supported_changes: ['set_budget'] },
    }))
    await send(user, 'Book a hotel')
    expect(await screen.findByRole('status')).toHaveTextContent('not supported')
    expect(screen.queryByRole('button', { name: 'Search for a place' })).toBeNull()
  })

  it.each([['Walk at most 10 minutes'], ['No museums'], ['Make the budget 8000 TL']])(
    'has the quick edit "%s", which only fills in the sentence',
    async (label) => {
      const submit = vi.fn<TextEditClient>()
      const { user } = show(submit)
      await user.click(screen.getByRole('textbox'))
      await user.click(screen.getByRole('button', { name: label }))
      expect(screen.getByRole('textbox')).toHaveValue(label)
      expect(submit).not.toHaveBeenCalled()
    },
  )

  it('takes at most the 1,000 characters the API accepts', () => {
    show(vi.fn())
    expect(screen.getByRole('textbox')).toHaveAttribute('maxlength', '1000')
  })
})
