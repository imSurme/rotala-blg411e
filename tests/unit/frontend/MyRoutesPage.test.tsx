/**
 * My routes, UI-07 (WBS-9.2). Tests FR-60, FR-61, FR-62 and FR-63; US-24; SC-04 in
 * tests/acceptance/features/saved_routes.feature.
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { RouteSummary, RoutesResult } from '@/api/savedRoutes'
import { MyRoutesPage } from '@/routes/MyRoutesPage'
import type { SubmitResult } from '@/trip/types'

const route = (over: Partial<RouteSummary>): RouteSummary => ({
  id: crypto.randomUUID(),
  title: null,
  start_date: '2026-12-26',
  day_count: 3,
  updated_at: '2026-11-24T10:00:00Z',
  version: 1,
  ...over,
})

const CULTURAL = route({ title: 'Cultural Istanbul', version: 4 })
const OLD_PLAN = route({
  title: 'Old plan',
  start_date: '2026-12-19',
  day_count: 2,
  updated_at: '2026-11-20T09:00:00Z',
})
const DRAFT = route({ start_date: '2027-01-02', day_count: 1, updated_at: '2026-11-25T12:00:00Z' })
const CHANGED = 'This route was changed elsewhere. Reload to see the latest version.'
const CONFLICT: SubmitResult = { ok: false, fieldErrors: {}, message: CHANGED, conflict: true }
const NOT_FOUND: SubmitResult = {
  ok: false,
  fieldErrors: {},
  message: 'Route not found',
  notFound: true,
}

// "Today" is fixed, and the tests run in UTC (vite.config.ts), where a day can differ from
// Istanbul's, so the page has to use Istanbul time itself (NFR-31).
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-11-26T09:00:00Z'))
})
afterEach(() => vi.useRealTimers())

type Load = () => Promise<RoutesResult>
type Change = (route: RouteSummary, title: string) => Promise<SubmitResult>
type Remove = (route: RouteSummary) => Promise<SubmitResult>

function setup({
  load = vi
    .fn<Load>()
    .mockResolvedValue({ ok: true, routes: { saved: [CULTURAL, OLD_PLAN], drafts: [DRAFT] } }),
  rename = vi.fn<Change>().mockResolvedValue({ ok: true }),
  remove = vi.fn<Remove>().mockResolvedValue({ ok: true }),
}: {
  load?: ReturnType<typeof vi.fn<Load>>
  rename?: ReturnType<typeof vi.fn<Change>>
  remove?: ReturnType<typeof vi.fn<Remove>>
} = {}) {
  const onPlanTrip = vi.fn()
  const onOpen = vi.fn()
  render(
    <MyRoutesPage
      load={load}
      rename={rename}
      remove={remove}
      onPlanTrip={onPlanTrip}
      onOpen={onOpen}
    />,
  )
  return { load, rename, remove, onPlanTrip, onOpen, user: userEvent.setup() }
}

const saved = () => within(screen.getByRole('region', { name: 'Saved routes' }))
const card = async (title: string) => within(await screen.findByRole('listitem', { name: title }))

describe('MyRoutesPage', () => {
  it('lists the saved routes in the given order, then the drafts with the 7-day note (FR-60)', async () => {
    setup()

    const items = await waitFor(() => saved().getAllByRole('listitem'))
    expect(items.map((item) => item.getAttribute('aria-label'))).toEqual([
      'Cultural Istanbul',
      'Old plan',
    ])
    expect(
      (await card('Cultural Istanbul')).getByText('Sat 26 Dec – Mon 28 Dec · 3 days'),
    ).toBeInTheDocument()
    expect((await card('Cultural Istanbul')).getByText('Changed 24 Nov')).toBeInTheDocument()

    const drafts = within(screen.getByRole('region', { name: 'Drafts' }))
    expect(drafts.getByText('Drafts are deleted after 7 days without changes.')).toBeInTheDocument()
    expect(drafts.getByRole('listitem', { name: 'Draft' })).toHaveTextContent('Sat 2 Jan · 1 day')
    expect(drafts.queryByRole('button', { name: /Delete|Rename/ })).not.toBeInTheDocument()
  })

  it('says that it is loading', async () => {
    let answer: (result: RoutesResult) => void = () => {}
    setup({
      load: vi.fn<Load>().mockImplementation(() => new Promise((resolve) => (answer = resolve))),
    })

    expect(screen.getByRole('status')).toHaveTextContent('Loading your routes…')
    // The shape of the list, for the eye only.
    expect(document.querySelector('.skeleton')).toHaveAttribute('aria-hidden', 'true')
    answer({ ok: true, routes: { saved: [], drafts: [] } })
    expect(await screen.findByText('No saved routes yet.')).toBeInTheDocument()
    expect(document.querySelector('.skeleton')).toBeNull()
  })

  it('offers to plan a trip when nothing is saved (UC-07 A2)', async () => {
    const { onPlanTrip, user } = setup({
      load: vi.fn<Load>().mockResolvedValue({ ok: true, routes: { saved: [], drafts: [] } }),
    })

    await user.click(await screen.findByRole('button', { name: 'Plan a trip' }))

    expect(onPlanTrip).toHaveBeenCalledOnce()
    expect(screen.queryByRole('region', { name: 'Drafts' })).not.toBeInTheDocument()
  })

  it.each([
    ['nothing at all', [], 'Plan a trip, then save its route to keep it here.'],
    ['only drafts', [DRAFT], 'Open a draft and choose Save to keep it here.'],
  ])('says how a route gets into the empty list, with %s (NFR-17)', async (_, drafts, hint) => {
    setup({ load: vi.fn<Load>().mockResolvedValue({ ok: true, routes: { saved: [], drafts } }) })

    expect(await screen.findByText(hint)).toBeInTheDocument()
  })

  it('shows why the list could not be loaded and tries again', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({
        ok: false,
        fieldErrors: {},
        message: 'Something went wrong. Please try again.',
      })
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL], drafts: [] } })
    const { user } = setup({ load })

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('listitem', { name: 'Cultural Istanbul' })).toBeInTheDocument()
  })

  it('renames a saved route and shows the list again (FR-61)', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL], drafts: [] } })
      .mockResolvedValueOnce({
        ok: true,
        routes: { saved: [{ ...CULTURAL, title: 'Istanbul in winter', version: 5 }], drafts: [] },
      })
    const { rename, user } = setup({ load })
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))

    const input = screen.getByRole('textbox', { name: 'Title' })
    expect(input).toHaveValue('Cultural Istanbul')
    expect(input).toHaveFocus()
    await user.clear(input)
    await user.type(input, 'Istanbul in winter')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(rename).toHaveBeenCalledExactlyOnceWith(CULTURAL, 'Istanbul in winter')
    expect(await screen.findByRole('listitem', { name: 'Istanbul in winter' })).toBeInTheDocument()
  })

  it('keeps the title when renaming is cancelled, and needs a title to save', async () => {
    const { rename, user } = setup()
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))

    await user.clear(screen.getByRole('textbox', { name: 'Title' }))
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.getByRole('listitem', { name: 'Cultural Istanbul' })).toBeInTheDocument()
    expect(rename).not.toHaveBeenCalled()
  })

  it("names an invalid title with the API's message", async () => {
    const { user } = setup({
      rename: vi.fn<Change>().mockResolvedValue({
        ok: false,
        fieldErrors: { title: 'String should have at most 200 characters' },
      }),
    })
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByText('String should have at most 200 characters')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Title' })).toHaveAttribute('aria-invalid', 'true')
  })

  it('keeps a saved route when the deletion is cancelled (FR-62, SC-04)', async () => {
    const { remove, user } = setup()
    await user.click((await card('Old plan')).getByRole('button', { name: 'Route actions' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete' }))

    expect(
      (await card('Old plan')).getByText('Delete "Old plan"? This cannot be undone.'),
    ).toBeInTheDocument()
    await user.click((await card('Old plan')).getByRole('button', { name: 'Cancel' }))

    expect(remove).not.toHaveBeenCalled()
    expect(screen.getByRole('listitem', { name: 'Old plan' })).toBeInTheDocument()
  })

  it('deletes a saved route after the confirmation and shows the list again (FR-62, SC-04)', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL, OLD_PLAN], drafts: [] } })
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL], drafts: [] } })
    const { remove, user } = setup({ load })
    await user.click((await card('Old plan')).getByRole('button', { name: 'Route actions' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete' }))

    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete route' }))

    expect(remove).toHaveBeenCalledExactlyOnceWith(OLD_PLAN)
    await waitFor(() =>
      expect(screen.queryByRole('listitem', { name: 'Old plan' })).not.toBeInTheDocument(),
    )
  })

  it('shows a refusal inside the changed card, and Reload shows the latest list (FR-63)', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL, OLD_PLAN], drafts: [] } })
      .mockResolvedValueOnce({
        ok: true,
        routes: {
          saved: [CULTURAL, { ...OLD_PLAN, title: 'Old plan, kept', version: 2 }],
          drafts: [],
        },
      })
    const { user } = setup({ load, remove: vi.fn<Remove>().mockResolvedValue(CONFLICT) })
    await user.click((await card('Old plan')).getByRole('button', { name: 'Route actions' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete route' }))

    const changed = await card('Old plan')
    expect(await changed.findByRole('alert')).toHaveTextContent(CHANGED)
    expect(changed.getByRole('button', { name: 'Delete' })).toHaveFocus()
    expect((await card('Cultural Istanbul')).queryByRole('alert')).not.toBeInTheDocument()
    await user.click(changed.getByRole('button', { name: 'Reload' }))

    expect(await screen.findByRole('listitem', { name: 'Old plan, kept' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows a refused rename in its card and closes the title field (FR-63)', async () => {
    const { user } = setup({ rename: vi.fn<Change>().mockResolvedValue(CONFLICT) })
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    const changed = await card('Cultural Istanbul')
    expect(await changed.findByRole('alert')).toHaveTextContent(CHANGED)
    expect(screen.queryByRole('textbox', { name: 'Title' })).not.toBeInTheDocument()
    expect(changed.getByRole('button', { name: 'Rename' })).toHaveFocus()
  })

  it('keeps the typed title after a reload, so saving again is one click (FR-61, FR-63, #212)', async () => {
    const latest = { ...CULTURAL, title: 'Renamed in another tab', version: 5 }
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL, OLD_PLAN], drafts: [] } })
      .mockResolvedValueOnce({
        ok: false,
        fieldErrors: {},
        message: 'Something went wrong. Please try again.',
      })
      .mockResolvedValueOnce({ ok: true, routes: { saved: [latest, OLD_PLAN], drafts: [] } })
      .mockResolvedValue({
        ok: true,
        routes: { saved: [{ ...latest, title: 'My winter trip', version: 6 }], drafts: [] },
      })
    const rename = vi
      .fn<Change>()
      .mockResolvedValueOnce(CONFLICT)
      .mockResolvedValueOnce({ ok: true })
    const { user } = setup({ load, rename })
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.clear(screen.getByRole('textbox', { name: 'Title' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'My winter trip')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(await screen.findByRole('button', { name: 'Reload' }))
    // A reload that fails first does not lose the title either.
    await user.click(await screen.findByRole('button', { name: 'Try again' }))

    const changed = await card('Renamed in another tab')
    const input = changed.getByRole('textbox', { name: 'Title' })
    expect(input).toHaveValue('My winter trip')
    expect(input).toHaveFocus()
    expect(screen.getAllByRole('textbox')).toHaveLength(1)
    await user.click(changed.getByRole('button', { name: 'Save' }))

    expect(rename).toHaveBeenLastCalledWith(latest, 'My winter trip')
    expect(await screen.findByRole('listitem', { name: 'My winter trip' })).toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('goes back to the latest title when the kept one is cancelled (#212)', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL], drafts: [] } })
      .mockResolvedValue({
        ok: true,
        routes: { saved: [{ ...CULTURAL, title: 'Renamed in another tab', version: 5 }], drafts: [] },
      })
    const { user } = setup({ load, rename: vi.fn<Change>().mockResolvedValue(CONFLICT) })
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), ', winter')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(await screen.findByRole('button', { name: 'Reload' }))

    const changed = await card('Renamed in another tab')
    await user.click(changed.getByRole('button', { name: 'Cancel' }))
    await user.click(changed.getByRole('button', { name: 'Rename' }))
    expect(changed.getByRole('textbox', { name: 'Title' })).toHaveValue('Renamed in another tab')
  })

  it('does not bring a cancelled title back when the list loads again (#212)', async () => {
    const answer = (title: string, version: number): RoutesResult => ({
      ok: true,
      routes: { saved: [{ ...CULTURAL, title, version }], drafts: [] },
    })
    const page = (load: Load) => (
      <MyRoutesPage
        load={load}
        rename={() => Promise.resolve(CONFLICT)}
        remove={() => Promise.resolve({ ok: true })}
        onPlanTrip={() => {}}
        onOpen={() => {}}
      />
    )
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce(answer('Cultural Istanbul', 4))
      .mockResolvedValue(answer('Renamed in another tab', 5))
    const user = userEvent.setup()
    const { rerender } = render(page(load))
    await user.click(
      (await card('Cultural Istanbul')).getByRole('button', { name: 'Route actions' }),
    )
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.type(screen.getByRole('textbox', { name: 'Title' }), ', winter')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await user.click(await screen.findByRole('button', { name: 'Reload' }))
    await user.click(await screen.findByRole('button', { name: 'Cancel' }))

    // Another `load`, as after a change of the language, finds the route changed once more.
    rerender(page(() => Promise.resolve(answer('Renamed again', 6))))

    expect(await screen.findByRole('listitem', { name: 'Renamed again' })).toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('offers Reload for a route deleted elsewhere, which takes it off the list (FR-60, UC-07)', async () => {
    const load = vi
      .fn<Load>()
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL, OLD_PLAN], drafts: [] } })
      .mockResolvedValueOnce({ ok: true, routes: { saved: [CULTURAL], drafts: [] } })
    const { user } = setup({ load, rename: vi.fn<Change>().mockResolvedValue(NOT_FOUND) })
    await user.click((await card('Old plan')).getByRole('button', { name: 'Route actions' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Rename' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await (await card('Old plan')).findByRole('alert')).toHaveTextContent('Route not found')
    await user.click((await card('Old plan')).getByRole('button', { name: 'Reload' }))

    await waitFor(() =>
      expect(screen.queryByRole('listitem', { name: 'Old plan' })).not.toBeInTheDocument(),
    )
    expect(screen.getByRole('listitem', { name: 'Cultural Istanbul' })).toBeInTheDocument()
  })

  it('moves the focus into the confirmation and back to the button that opened it (NFR-20)', async () => {
    const { user } = setup()
    const oldPlan = await card('Old plan')

    await user.click(oldPlan.getByRole('button', { name: 'Route actions' }))
    await user.click(oldPlan.getByRole('button', { name: 'Delete' }))
    expect(oldPlan.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    await user.click(oldPlan.getByRole('button', { name: 'Cancel' }))
    expect(oldPlan.getByRole('button', { name: 'Delete' })).toHaveFocus()

    await user.click(oldPlan.getByRole('button', { name: 'Rename' }))
    await user.click(oldPlan.getByRole('button', { name: 'Cancel' }))
    expect(oldPlan.getByRole('button', { name: 'Rename' })).toHaveFocus()
  })

  it('says when each route changed in Istanbul time, with the year when it is not this one (NFR-31)', async () => {
    setup({
      load: vi.fn<Load>().mockResolvedValue({
        ok: true,
        routes: {
          saved: [
            // 01:00 on 26 November in Istanbul, the day the test runs.
            route({ title: 'Changed after midnight', updated_at: '2026-11-25T22:00:00Z' }),
            // 01:30 on 25 November in Istanbul, still 24 November in UTC.
            route({ title: 'Changed late', updated_at: '2026-11-24T22:30:00Z' }),
            route({ title: 'Changed last year', updated_at: '2025-12-30T10:00:00Z' }),
          ],
          drafts: [],
        },
      }),
    })

    expect((await card('Changed after midnight')).getByText('Changed today')).toBeInTheDocument()
    expect((await card('Changed late')).getByText('Changed 25 Nov')).toBeInTheDocument()
    expect((await card('Changed last year')).getByText('Changed 30 Dec 2025')).toBeInTheDocument()
  })

  it('opens a saved route or a draft in the route view (UC-07, UC-04)', async () => {
    const { onOpen, user } = setup()

    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Open' }))
    await user.click(
      within(screen.getByRole('listitem', { name: 'Draft' })).getByRole('button', { name: 'Open' }),
    )

    expect(onOpen).toHaveBeenNthCalledWith(1, CULTURAL.id)
    expect(onOpen).toHaveBeenNthCalledWith(2, DRAFT.id)
  })
})

it('opens card actions from a single menu, keeps a failed title and deletes drafts (FR-61–63)', async () => {
  const { user, remove } = setup({
    rename: vi
      .fn<Change>()
      .mockResolvedValue({ ok: false, fieldErrors: {}, message: 'Connection failed' }),
  })
  const item = await card('Cultural Istanbul')
  await user.click(item.getByRole('button', { name: 'Route actions' }))
  await user.click(item.getByRole('button', { name: 'Rename' }))
  const input = item.getByRole('textbox', { name: 'Title' })
  await user.clear(input)
  await user.type(input, 'New title')
  await user.click(item.getByRole('button', { name: 'Save' }))
  await item.findByText('Connection failed')
  await user.click(item.getByRole('button', { name: 'Rename' }))
  expect(item.getByRole('textbox', { name: 'Title' })).toHaveValue('New title')
  await user.click(item.getByRole('button', { name: 'Cancel' }))
  const draft = await card('Draft')
  await user.click(draft.getByRole('button', { name: 'Route actions' }))
  await user.click(draft.getByRole('button', { name: 'Delete' }))
  await user.click(draft.getByRole('button', { name: 'Delete route' }))
  expect(remove).toHaveBeenCalledWith(DRAFT)
})

it('prevents a second card from changing while a request is pending (FR-63)', async () => {
  let finish!: (result: SubmitResult) => void
  const { user } = setup({
    rename: vi.fn<Change>().mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve
        }),
    ),
  })
  const item = await card('Cultural Istanbul')
  await user.click(item.getByRole('button', { name: 'Route actions' }))
  await user.click(item.getByRole('button', { name: 'Rename' }))
  await user.click(item.getByRole('button', { name: 'Save' }))
  const other = await card('Old plan')
  expect(other.getByRole('button', { name: 'Route actions' })).toBeDisabled()
  finish(CONFLICT)
  expect(await item.findByRole('alert')).toHaveTextContent(CHANGED)
  expect(other.getByRole('button', { name: 'Route actions' })).toBeEnabled()
})
