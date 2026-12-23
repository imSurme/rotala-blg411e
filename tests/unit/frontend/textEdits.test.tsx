/**
 * Editing a route with a sentence: the client and the texts of `POST /routes/{id}/text-edits`
 * (contract in #149, backend/app/schemas/text_edit.py). Tests FR-44 to FR-49, FR-63, NFR-04 and
 * BR-13; natural_language_editing.feature (@SC-02).
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { editByText, undoTextEdit, type TextEditResult } from '@/api/textEdits'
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

  it('sends recent chat history when provided (CR-16)', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, { status: 'reply', reply: 'Try Topkapı!', suggested_places: [], options: [] }),
    )

    await editByText(STORED, {
      text: 'What about rainy days?',
      history: [
        { role: 'user', text: 'Hello' },
        { role: 'assistant', text: 'Hi! How can I help with your route?' },
      ],
    })

    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toStrictEqual({
      version: STORED.version,
      text: 'What about rainy days?',
      history: [
        { role: 'user', text: 'Hello' },
        { role: 'assistant', text: 'Hi! How can I help with your route?' },
      ],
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
    {
      status: 'reply',
      reply: 'Archaeology Museums is a great indoor choice.',
      suggested_places: [
        {
          place_id: 13,
          name: 'İstanbul Arkeoloji Müzeleri',
          name_en: 'Istanbul Archaeology Museums',
          category_code: 'museum',
          district: 'Fatih',
        },
      ],
      options: ['Add Istanbul Archaeology Museums'],
    },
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
    ['no reply text', { status: 'reply', suggested_places: [], options: [] }],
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
    [
      { type: 'move_place', place_id: 11, place_name: 'Galata Tower', day: 2 },
      'Galata Tower moved to day 2.',
    ],
    [{ type: 'swap_days', day: 1, other_day: 2 }, 'Day 1 and day 2 swapped.'],
    [
      {
        type: 'replace_place',
        replaced_place_id: 11,
        replaced_place_name: 'Galata Tower',
        place_id: 13,
        place_name: 'Pera Museum',
      },
      'Galata Tower replaced with Pera Museum.',
    ],
    [{ type: 'set_pace', pace: 'relaxed' }, 'Pace set to relaxed.'],
    [{ type: 'set_budget_level', budget_level: 'economy' }, 'Budget level set to economy.'],
    [
      { type: 'set_accommodation_stop', accommodation_enabled: true, accommodation_when: 'end' },
      'Return to accommodation added.',
    ],
    [
      {
        type: 'set_accommodation_stop',
        accommodation_enabled: true,
        accommodation_when: 'midday',
        day: 1,
      },
      'Midday accommodation break added on day 1.',
    ],
    [
      {
        type: 'set_accommodation_stop',
        accommodation_enabled: false,
        accommodation_when: 'end',
        day: 2,
      },
      'Return to accommodation removed on day 2.',
    ],
  ] as const)('change %o', (change, text) => {
    expect(changeText(change)).toBe(text)
  })

  it.each([
    [{ code: 'walking_limit_ignored', minutes: 40 }, /40 minutes.*20/],
    [{ code: 'place_already_in_route', place_name: 'Pera' }, /Pera is already in your route/],
    [{ code: 'place_not_in_route', place_name: 'Pera' }, /Pera is not in your route/],
    [{ code: 'place_already_on_day', place_name: 'Pera', day: 2 }, /Pera is already on day 2/],
    [{ code: 'same_day_swap_ignored', day: 1 }, /Day 1 cannot be swapped with itself/],
    [{ code: 'no_accommodation' }, /No accommodation location was set/],
    [{ code: 'no_replacement_found', place_name: 'Pera' }, /No suitable replacement.*Pera/],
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

describe('undoTextEdit (CR-16)', () => {
  it('sends the version of the edit and takes only a newer version of the same route', async () => {
    fetchMock.mockResolvedValueOnce(json(200, NEXT)).mockResolvedValueOnce(json(200, STORED))

    expect(await undoTextEdit(STORED)).toEqual({ ok: true, data: NEXT })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/routes/${STORED.id}/text-edits/undo`)
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({ version: STORED.version })
    expect((await undoTextEdit(STORED)).ok).toBe(false)
  })

  it('asks for a reload when there is nothing to undo any more (FR-63)', async () => {
    const detail = 'There is no assistant edit to undo'
    fetchMock.mockResolvedValueOnce(json(409, { detail }))
    expect(await undoTextEdit(STORED)).toMatchObject({ ok: false, reload: true, message: detail })
  })
})

describe('the warnings an edit caused (FR-42, FR-48, CR-16)', () => {
  const notices = [
    { code: 'budget_exceeded', amount_try: '550.00', at_least: false },
    { code: 'budget_exceeded', amount_try: '550.00', at_least: true },
    { code: 'day_overloaded', day: 2 },
    { code: 'day_window_exceeded', day: 3 },
    { code: 'place_closed', place_name: 'Topkapı Sarayı', day: 1 },
  ] as const

  it('names the amount, the day or the place in English', () => {
    expect(notices.map(noticeText)).toEqual([
      'The planned costs are now ₺550 above your budget.',
      'The planned costs are now at least ₺550 above your budget.',
      'Day 2 is now longer than your pace allows.',
      'Day 3 now runs past its usual end.',
      'Topkapı Sarayı is closed at the planned time.',
    ])
  })

  it('names them in Turkish (NFR-31)', () => {
    chooseLanguage('tr')
    expect(notices.map(noticeText)).toEqual([
      'Planlanan masraflar artık bütçeni ₺550 aşıyor.',
      'Planlanan masraflar artık bütçeni en az ₺550 aşıyor.',
      '2. gün artık seçtiğin tempoya göre fazla uzun.',
      '3. gün artık her zamanki bitiş saatini aşıyor.',
      'Topkapı Sarayı planlanan saatte kapalı.',
    ])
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

  it('shows a new warning next to the reply and keeps it in the conversation (FR-42, CR-16)', async () => {
    const submit = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'applied',
          route: NEXT,
          changes: [{ type: 'set_budget', budget_try: '2600.00' }],
          notices: [
            { code: 'gaps_not_filled' },
            { code: 'budget_exceeded', amount_try: '550.00', at_least: false },
          ],
          reply: 'I lowered the budget.',
        },
      })
      .mockResolvedValueOnce({ ok: true, data: { status: 'unchanged', notices: [] } })
    const { user } = show(submit)
    await send(user, 'Budget 2600')

    const warning = 'The planned costs are now ₺550 above your budget.'
    expect((await screen.findByText(warning)).closest('[role="status"]')).toHaveTextContent(
      'I lowered the budget.',
    )
    await send(user, 'Thanks')
    expect(submit.mock.calls[1][1].history[1]).toEqual({
      role: 'assistant',
      text: `I lowered the budget. ${warning}`,
    })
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

  it.each([['Walk at most 5 minutes'], ['No museums'], ['Make the budget 12000 TL']])(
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

  it('renders a grounded conversational reply, lets the traveler add a suggested place, and sends multi-turn history (CR-16, NFR-27)', async () => {
    const submit = vi
      .fn<TextEditClient>()
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'reply',
          reply: 'Rain is likely on day 1 — try Istanbul Archaeology Museums indoors.',
          suggested_places: [
            {
              place_id: 104,
              name: 'İstanbul Arkeoloji Müzeleri',
              name_en: 'Istanbul Archaeology Museums',
              category_code: 'museum',
              district: 'Fatih',
            },
          ],
          options: ['Make pace relaxed'],
        },
      })
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'applied',
          route: NEXT,
          reply: 'Added Istanbul Archaeology Museums to your route.',
          changes: [
            {
              type: 'add_place',
              place_id: 104,
              place_name: 'İstanbul Arkeoloji Müzeleri',
              day: 1,
            },
          ],
          notices: [],
        },
      })
    const { user, onApply } = show(submit)

    await send(user, 'What if it rains?')

    expect(
      await screen.findByText('Rain is likely on day 1 — try Istanbul Archaeology Museums indoors.'),
    ).toBeVisible()
    expect(screen.getByText('Istanbul Archaeology Museums')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Make pace relaxed' })).toBeVisible()
    expect(onApply).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: /Add Istanbul Archaeology Museums/i }))

    expect(submit).toHaveBeenLastCalledWith(STORED, {
      text: 'Add İstanbul Arkeoloji Müzeleri',
      history: [
        { role: 'user', text: 'What if it rains?' },
        {
          role: 'assistant',
          text: 'Rain is likely on day 1 — try Istanbul Archaeology Museums indoors.',
        },
      ],
    })
    expect(onApply).toHaveBeenCalledExactlyOnceWith(NEXT)
    expect(await screen.findByText('Added Istanbul Archaeology Museums to your route.')).toBeVisible()
  })

  it('keeps the original request when a clarification follows a quick-reply chip click (CR-16)', async () => {
    const submit = vi
      .fn<TextEditClient>()
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'reply',
          reply: 'Day 1 looks busy.',
          suggested_places: [],
          options: ['Remove a stop from day 1'],
        },
      })
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'clarification',
          reason: 'llm',
          question: 'Which stop should I remove?',
          options: ['Galata Tower', 'Topkapı Palace'],
        },
      })
      .mockResolvedValueOnce({
        ok: true,
        data: {
          status: 'applied',
          route: NEXT,
          changes: [{ type: 'remove_place', place_id: 11, place_name: 'Galata Tower' }],
          notices: [],
        },
      })
    const { user, onApply } = show(submit)

    await send(user, 'How is day 1?')
    await user.click(await screen.findByRole('button', { name: 'Remove a stop from day 1' }))
    await user.click(await screen.findByRole('button', { name: 'Galata Tower' }))

    expect(submit).toHaveBeenLastCalledWith(STORED, {
      text: 'Galata Tower',
      clarification: {
        original_request: 'Remove a stop from day 1',
        question: 'Which stop should I remove?',
      },
    })
    expect(onApply).toHaveBeenCalledExactlyOnceWith(NEXT)
  })

  it('keeps chat history across dismissing and reopening until cleared explicitly (CR-16)', async () => {
    const submit = vi
      .fn<TextEditClient>()
      .mockResolvedValueOnce({
        ok: true,
        data: { status: 'reply', reply: 'Day 1 starts at Sultan Ahmed Mosque.', suggested_places: [], options: [] },
      })
      .mockResolvedValueOnce({
        ok: true,
        data: { status: 'reply', reply: 'Day 2 starts at Galata Tower.', suggested_places: [], options: [] },
      })
    const { user } = show(submit)

    await send(user, 'Where does day 1 start?')
    expect(await screen.findByText('Day 1 starts at Sultan Ahmed Mosque.')).toBeVisible()

    // Dismissing collapses the panel without erasing history
    await user.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByText('Day 1 starts at Sultan Ahmed Mosque.')).toBeNull()

    // Focusing the input restores the previous conversation and sends history on the next turn
    await user.click(screen.getByRole('textbox'))
    expect(screen.getByText('Day 1 starts at Sultan Ahmed Mosque.')).toBeVisible()
    await send(user, 'And day 2?')
    expect(submit).toHaveBeenLastCalledWith(STORED, {
      text: 'And day 2?',
      history: [
        { role: 'user', text: 'Where does day 1 start?' },
        { role: 'assistant', text: 'Day 1 starts at Sultan Ahmed Mosque.' },
      ],
    })
    expect(await screen.findByText('Day 2 starts at Galata Tower.')).toBeVisible()

    // Clicking Clear chat explicitly resets the thread
    await user.click(screen.getByRole('button', { name: 'Clear chat' }))
    expect(screen.queryByText('Day 1 starts at Sultan Ahmed Mosque.')).toBeNull()
  })

  it('closes the open reply panel when clicking outside while preserving history (CR-16)', async () => {
    const submit = vi.fn<TextEditClient>().mockResolvedValueOnce({
      ok: true,
      data: { status: 'reply', reply: 'Topkapı is in Fatih.', suggested_places: [], options: [] },
    })
    render(
      <>
        <TextEditor
          route={STORED}
          submit={submit}
          onApply={vi.fn()}
          onFindPlace={vi.fn()}
          onReload={vi.fn()}
        />
        <button type="button">Map area</button>
      </>,
    )
    const user = userEvent.setup()
    await send(user, 'Where is Topkapı?')
    expect(await screen.findByText('Topkapı is in Fatih.')).toBeVisible()

    // Clicking inside the open panel keeps it open
    await user.click(screen.getByText('Topkapı is in Fatih.'))
    expect(screen.getByText('Topkapı is in Fatih.')).toBeVisible()

    await user.click(screen.getByRole('button', { name: 'Map area' }))
    expect(screen.queryByText('Topkapı is in Fatih.')).toBeNull()

    await user.click(screen.getByRole('textbox'))
    expect(screen.getByText('Topkapı is in Fatih.')).toBeVisible()

    // Clicking on a history bubble inside the reopened panel also keeps it open
    await user.click(screen.getByText('Topkapı is in Fatih.'))
    expect(screen.getByText('Topkapı is in Fatih.')).toBeVisible()
  })

  it('formats day hours and visit duration changes and notices in EN and TR (CR-16)', () => {
    expect(changeText({ type: 'set_day_hours', start_time: '11:00', end_time: '19:30' })).toBe(
      'Daily hours set to 11:00–19:30.',
    )
    expect(changeText({ type: 'set_day_hours', start_time: '10:30' })).toBe(
      'Days now start at 10:30.',
    )
    expect(changeText({ type: 'set_day_hours', end_time: '20:00' })).toBe(
      'Days now end by 20:00.',
    )
    expect(
      changeText({
        type: 'set_visit_duration',
        place_id: 102,
        place_name: 'Topkapı Sarayı',
        minutes: 180,
      }),
    ).toBe('Visit time at Topkapı Sarayı set to 180 minutes.')
    expect(noticeText({ code: 'day_hours_out_of_range' })).toContain('06:00 and 14:00')
    expect(
      noticeText({
        code: 'visit_duration_out_of_range',
        place_name: 'Topkapı Sarayı',
        minutes: 600,
      }),
    ).toContain('15 to 360 minutes')
    expect(supportedText(['set_day_hours', 'set_visit_duration'])).toBe(
      'daily start and end hours, visit duration for a place',
    )

    chooseLanguage('tr')
    expect(changeText({ type: 'set_day_hours', start_time: '11:00', end_time: '19:30' })).toBe(
      'Günlük saatler 11:00–19:30 olarak ayarlandı.',
    )
    expect(
      changeText({
        type: 'set_visit_duration',
        place_id: 102,
        place_name: 'Topkapı Sarayı',
        minutes: 180,
      }),
    ).toBe('Topkapı Sarayı için ziyaret süresi 180 dakika olarak ayarlandı.')
    expect(noticeText({ code: 'day_hours_out_of_range' })).toContain('06:00–14:00')
    expect(
      noticeText({
        code: 'visit_duration_out_of_range',
        place_name: 'Topkapı Sarayı',
        minutes: 600,
      }),
    ).toContain('15–360 dakika')
    expect(changeText({ type: 'set_visitor_type', visitor_type: 'citizen' })).toContain(
      'T.C. vatandaşı',
    )
    expect(changeText({ type: 'set_start_date', start_date: '2099-05-20' })).toContain('2099-05-20')
    expect(noticeText({ code: 'start_date_in_past' })).toContain('geçmiş')
    expect(changeText({ type: 'set_transit_modes', transit_modes: ['SUBWAY'] })).toContain('metro')
    expect(changeText({ type: 'set_transit_modes', transit_modes: [] })).toContain(
      'Tüm toplu taşıma',
    )
    expect(
      changeText({
        type: 'set_meal_times',
        lunch_time: '14:00',
        dinner_time: '20:00',
        minutes: 45,
      }),
    ).toContain('öğle 14:00')
    expect(noticeText({ code: 'meal_times_out_of_range' })).toContain('10:00–16:00')
  })

  it('calls onAddPlace directly when clicking a suggested place card (FR-52, CR-16)', async () => {
    const onAddPlace = vi.fn()
    const submit = vi.fn<TextEditClient>().mockResolvedValueOnce({
      ok: true,
      data: {
        status: 'reply',
        reply: 'Try İstanbul Arkeoloji Müzeleri.',
        suggested_places: [
          {
            place_id: 104,
            name: 'İstanbul Arkeoloji Müzeleri',
            name_en: 'Istanbul Archaeology Museums',
            category_code: 'museum',
            district: 'Fatih',
          },
        ],
        options: [],
      },
    })
    render(
      <TextEditor
        route={STORED}
        submit={submit}
        onApply={vi.fn()}
        onFindPlace={vi.fn()}
        onAddPlace={onAddPlace}
        onReload={vi.fn()}
      />,
    )
    const user = userEvent.setup()
    await send(user, 'Suggest an indoor museum')
    await user.click(await screen.findByRole('button', { name: 'Add Istanbul Archaeology Museums' }))

    expect(onAddPlace).toHaveBeenCalledWith(expect.objectContaining({ place_id: 104 }))
    expect(submit).toHaveBeenCalledTimes(1)
  })

  it('keeps chat history across externalEdit bumps and hides redundant add option chips (CR-16)', async () => {
    const submit = vi.fn<TextEditClient>().mockResolvedValueOnce({
      ok: true,
      data: {
        status: 'reply',
        reply: 'Kadıköy nearby spots:',
        suggested_places: [
          {
            place_id: 104,
            name: 'İstanbul Arkeoloji Müzeleri',
            name_en: 'Istanbul Archaeology Museums',
            category_code: 'museum',
            district: 'Fatih',
          },
        ],
        options: ['Add Istanbul Archaeology Museums', 'Make pace relaxed'],
      },
    })
    const { rerender } = render(
      <TextEditor
        route={STORED}
        externalEdit={0}
        submit={submit}
        onApply={vi.fn()}
        onFindPlace={vi.fn()}
        onAddPlace={vi.fn()}
        onReload={vi.fn()}
      />,
    )
    const user = userEvent.setup()
    await send(user, 'Any places nearby?')
    expect(await screen.findByText('Kadıköy nearby spots:')).toBeVisible()
    // Redundant "Add ..." chip hidden while card is shown; non-add chip kept
    expect(
      screen.getAllByRole('button', { name: 'Add Istanbul Archaeology Museums' }),
    ).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Make pace relaxed' })).toBeVisible()

    // Bumping externalEdit (e.g. after direct +Add) preserves chat history and marks added place
    const withAdded = {
      ...NEXT,
      route: {
        ...NEXT.route,
        days: [
          {
            ...NEXT.route.days[0],
            stops: [
              ...NEXT.route.days[0].stops,
              {
                kind: 'visit' as const,
                position: 9,
                place_id: 104,
                arrival_minute: 900,
                departure_minute: 960,
                travel_mode: 'walking' as const,
                travel_minutes_from_previous: 5,
                cost_try: '0.00',
              },
            ],
          },
          ...NEXT.route.days.slice(1),
        ],
      },
    }
    rerender(
      <TextEditor
        route={withAdded}
        externalEdit={1}
        submit={submit}
        onApply={vi.fn()}
        onFindPlace={vi.fn()}
        onAddPlace={vi.fn()}
        onReload={vi.fn()}
      />,
    )
    expect(screen.getByText('Kadıköy nearby spots:')).toBeVisible()
    expect(
      screen.getByRole('button', { name: 'Add Istanbul Archaeology Museums' }),
    ).toBeDisabled()
  })
})
