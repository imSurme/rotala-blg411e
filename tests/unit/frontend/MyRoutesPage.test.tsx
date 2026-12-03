/**
 * My routes, UI-07 (WBS-9.2). Tests FR-60, FR-61, FR-62 and FR-63; US-24; SC-04 in
 * tests/acceptance/features/saved_routes.feature.
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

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
    answer({ ok: true, routes: { saved: [], drafts: [] } })
    expect(await screen.findByText('No saved routes yet.')).toBeInTheDocument()
  })

  it('offers to plan a trip when nothing is saved (UC-07 A2)', async () => {
    const { onPlanTrip, user } = setup({
      load: vi.fn<Load>().mockResolvedValue({ ok: true, routes: { saved: [], drafts: [] } }),
    })

    await user.click(await screen.findByRole('button', { name: 'Plan a trip' }))

    expect(onPlanTrip).toHaveBeenCalledOnce()
    expect(screen.queryByRole('region', { name: 'Drafts' })).not.toBeInTheDocument()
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
    await user.click((await card('Cultural Istanbul')).getByRole('button', { name: 'Rename' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByText('String should have at most 200 characters')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Title' })).toHaveAttribute('aria-invalid', 'true')
  })

  it('keeps a saved route when the deletion is cancelled (FR-62, SC-04)', async () => {
    const { remove, user } = setup()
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
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete' }))

    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete route' }))

    expect(remove).toHaveBeenCalledExactlyOnceWith(OLD_PLAN)
    await waitFor(() =>
      expect(screen.queryByRole('listitem', { name: 'Old plan' })).not.toBeInTheDocument(),
    )
  })

  it('asks to reload when the route was changed elsewhere, and reloads (FR-63)', async () => {
    const { load, user } = setup({
      remove: vi
        .fn<Remove>()
        .mockResolvedValue({ ok: false, fieldErrors: {}, message: CHANGED, conflict: true }),
    })
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete' }))
    await user.click((await card('Old plan')).getByRole('button', { name: 'Delete route' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(CHANGED)
    await user.click(screen.getByRole('button', { name: 'Reload' }))

    expect(load).toHaveBeenCalledTimes(2)
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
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
