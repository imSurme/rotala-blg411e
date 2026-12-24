/**
 * The museum card on the route page (WBS-14.1, WBS-8.1; R16 #176, CR-07 #231): the card line with
 * both prices, the saving and the source, the card's charge on its day, and what each visit costs
 * with the card, a shared ticket or an extra charge. Tests FR-70, FR-35, FR-54 and FR-55; UC-14;
 * the acceptance criteria of #176 for the page.
 */
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { getVisit } from '@/api/visits'
import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'
import { routeChanges } from '@/routes/routeChanges'
import type { TextEditClient } from '@/routes/TextEditor'

import {
  CHEAPER,
  MANDATORY,
  PASS,
  SINGLE,
  WINDOW,
  covered,
  day,
  fee,
  routeWith,
  visit,
  type Pricing,
} from './cardRoutes'

vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) })) // tested in streetPaths.test.tsx
vi.mock('@/api/visits', async (original) => ({
  ...(await original<typeof import('@/api/visits')>()),
  getVisit: vi.fn(),
}))

afterEach(() => act(() => chooseLanguage('en')))

function show(pricing: Pricing | null, warnings?: string[], editText?: TextEditClient) {
  const route = routeWith(pricing, warnings)
  render(
    <RouteView
      load={() => Promise.resolve({ ok: true, route })}
      save={vi.fn()}
      editText={editText}
      onBack={() => undefined}
    />,
  )
  return userEvent.setup()
}

const line = () => screen.findByRole('region', { name: 'Museum card' })
const stop = (name: string) => within(screen.getByRole('listitem', { name }))

describe('the card line', () => {
  it('shows the card, both prices, the saving and the source with its date (FR-70)', async () => {
    show(CHEAPER)

    const card = await line()
    expect(card).toHaveTextContent('MüzeKart: ₺300')
    expect(card).toHaveTextContent(
      'Single tickets for the covered museums ₺2,450, with the MüzeKart ₺300. You save ₺2,150.',
    )
    expect(card).toHaveTextContent('checked on 22 Dec 2026')
    expect(within(card).getByRole('link', { name: 'Official price' })).toHaveAttribute(
      'href',
      'https://example.test/tariff',
    )
  })

  it('uses singular wording when the card comparison covers one museum', async () => {
    show({
      ...CHEAPER,
      visits: [visit(11), covered(12), visit(13), visit(14)],
      comparison: {
        ...CHEAPER.comparison!,
        window: { ...WINDOW, covered_place_ids: [12] },
        verified_single_tickets_try: '2250.00',
        verified_saving_try: '1950.00',
      },
      purchase: { ...WINDOW, covered_place_ids: [12], quote: CHEAPER.purchase!.quote },
      explanation: {
        ...CHEAPER.explanation!,
        verified_single_tickets_try: '2250.00',
        verified_saving_try: '1950.00',
      },
    })

    const card = await line()
    expect(card).toHaveTextContent(
      'Single ticket for the covered museum ₺2,250, with the MüzeKart ₺300. You save ₺1,950.',
    )
    act(() => chooseLanguage('tr'))
    expect(screen.getByRole('region', { name: 'Müze kartı' })).toHaveTextContent(
      'Kapsanan müze bileti ₺2.250, MüzeKart ile ₺300. ₺1.950 tasarruf edersin.',
    )
  })

  it('shows both prices and no saving when single tickets cost less', async () => {
    show(SINGLE)

    const card = await line()
    expect(card).toHaveTextContent('No museum card needed')
    expect(card).toHaveTextContent(
      'Single tickets for the covered museums ₺260, with the MüzeKart ₺300.',
    )
    expect(card).not.toHaveTextContent(/save/i)
  })

  it('claims no saving for a card that a place needs', async () => {
    show(MANDATORY)

    const card = await line()
    expect(card).toHaveTextContent('MüzeKart: ₺300')
    expect(card).toHaveTextContent('Part of this route opens only with this card.')
    expect(card).not.toHaveTextContent(/save|single tickets/i)
    expect(within(card).getByRole('link', { name: 'Official price' })).toBeInTheDocument()
  })

  it('says that the cost is not known when a needed card cannot be priced', async () => {
    show({
      ...MANDATORY,
      selected_option: 'single_tickets',
      purchase: null,
      visits: [
        visit(11),
        visit(12),
        visit(13, {
          admission: 'unknown',
          effective_admission_try: null,
          requires_card: true,
        }),
        visit(14),
      ],
      total: { known_try: '1000.00', complete: false },
      days: [day(1, '0.00', '500.00', false), day(2, '0.00', '500.00')],
      explanation: {
        ...MANDATORY.explanation!,
        code: 'mandatory_card_unpriced',
        card_price_try: null,
      },
    })

    const card = await line()
    expect(card).toHaveTextContent('Part of this route opens only with the MüzeKart')
    expect(card).toHaveTextContent('the cost of that visit is not known')
    expect(within(card).queryByRole('link')).not.toBeInTheDocument()
    const museum = stop('İstanbul Arkeoloji Müzeleri')
    expect(museum.getByText('Unknown')).toBeInTheDocument()
    expect(museum.getByText('Entry only with the MüzeKart')).toBeInTheDocument()
  })

  it('shows the euro price and five-day validity of the MuseumPass', async () => {
    show({
      ...CHEAPER,
      visitor_type: 'foreign',
      comparison: { ...CHEAPER.comparison!, card_quote: PASS },
      purchase: { ...WINDOW, quote: PASS },
      explanation: { ...CHEAPER.explanation!, card_code: 'museum_pass_istanbul' },
    })

    const card = await line()
    expect(card).toHaveTextContent('MuseumPass İstanbul: ₺5,796 (€105)')
    expect(card).toHaveTextContent('Valid for 5 calendar days.')
    act(() => chooseLanguage('tr'))
    expect(screen.getByRole('region', { name: 'Müze kartı' })).toHaveTextContent(
      '5 takvim günü geçerlidir.',
    )
  })

  it('does not link an unsafe source URL while keeping the checked date', async () => {
    show({
      ...CHEAPER,
      purchase: {
        ...WINDOW,
        quote: {
          ...CHEAPER.purchase!.quote,
          source: { source_url: 'javascript:alert(1)', checked_at: '2026-12-22' },
        },
      },
    })

    const card = await line()
    expect(within(card).queryByRole('link')).not.toBeInTheDocument()
    expect(card).toHaveTextContent('checked on 22 Dec 2026')
  })

  it.each([
    ['cards are off', null],
    ['no card can be used', { ...SINGLE, comparison: null, explanation: null }],
  ])('is not shown when %s', async (_, pricing) => {
    show(pricing as Pricing | null)

    await screen.findByRole('heading', { name: 'Cultural Istanbul' })
    expect(screen.queryByRole('region', { name: 'Museum card' })).not.toBeInTheDocument()
  })

  it('does not say that no card is needed when a card-only visit has no price', async () => {
    const late = visit(13, {
      admission: 'unknown',
      effective_admission_try: null,
      requires_card: true,
    })
    show({
      ...SINGLE,
      mandatory: true,
      visits: SINGLE.visits.map((v) => (v.place_id === 13 ? late : v)),
      total: { ...SINGLE.total, complete: false },
    })

    const card = await line()
    expect(card).not.toHaveTextContent('No museum card needed')
    expect(card).toHaveTextContent('MüzeKart: ₺300')
    expect(card).toHaveTextContent(
      'Single tickets for the covered museums ₺260, with the MüzeKart ₺300.',
    )
    expect(card).toHaveTextContent('the cost of that visit is not known')
  })

  it('claims a saving only when the API gives one', async () => {
    show({
      ...CHEAPER,
      explanation: { ...CHEAPER.explanation!, verified_saving_try: null },
    })

    const card = await line()
    expect(card).toHaveTextContent(
      'Single tickets for the covered museums ₺2,450, with the MüzeKart ₺300.',
    )
    expect(card).not.toHaveTextContent(/save|NaN/i)
  })

  it.each([
    ['en', '€105.50'],
    ['tr', '€105,50'],
  ] as const)('writes euro cents in %s as %s', async (language, price) => {
    act(() => chooseLanguage(language))
    show({ ...CHEAPER, purchase: { ...WINDOW, quote: { ...PASS, amount: '105.50' } } })

    const name = language === 'en' ? 'Museum card' : 'Müze kartı'
    expect(await screen.findByRole('region', { name })).toHaveTextContent(price)
  })

  it('is in Turkish when the traveler chooses Turkish (NFR-31)', async () => {
    show(CHEAPER)
    await line()
    act(() => chooseLanguage('tr'))

    const card = screen.getByRole('region', { name: 'Müze kartı' })
    expect(card).toHaveTextContent('MüzeKart: ₺300')
    expect(card).toHaveTextContent(
      'Kapsanan müzelerin tek tek biletleri ₺2.450, MüzeKart ile ₺300. ₺2.150 tasarruf edersin.',
    )
    expect(card).toHaveTextContent('22 Ara 2026')
    expect(card).not.toHaveTextContent(/ticket|card|checked|save/i)
  })
})

describe('the costs of the visits and days', () => {
  it('shows a covered visit with the card, not its ticket or "Free"', async () => {
    show(CHEAPER)
    await line()

    const palace = stop('Topkapı Palace')
    expect(palace.getByText('With the card')).toBeInTheDocument()
    expect(palace.getByText('Entry with the MüzeKart')).toBeInTheDocument()
    expect(palace.queryByText('₺2,400')).not.toBeInTheDocument()
    expect(palace.queryByText('Free')).not.toBeInTheDocument()
    expect(stop('Sultan Ahmed Mosque').getByText('Free')).toBeInTheDocument()
    expect(stop('Lunch').getByText('₺800')).toBeInTheDocument()
  })

  it("charges the card once, on the day it is bought, in that day's list", async () => {
    const user = show(CHEAPER)
    await line()

    const panel = within(screen.getByRole('tabpanel'))
    expect(panel.getByText('Buy the MüzeKart')).toBeInTheDocument()
    expect(panel.getByText('₺300')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /Day 2/ }))
    expect(panel.queryByText('Buy the MüzeKart')).not.toBeInTheDocument()
    expect(stop('Galata Tower').getByText('₺400')).toBeInTheDocument()
  })

  it('charges the card on a later day when charge_day is greater than 1', async () => {
    const user = show({
      ...CHEAPER,
      purchase: { ...WINDOW, charge_day: 2, quote: CHEAPER.purchase!.quote },
      days: [day(1, '0.00', '2500.00'), day(2, '300.00', '1200.00')],
    })
    await line()

    const panel = within(screen.getByRole('tabpanel'))
    expect(panel.queryByText('Buy the MüzeKart')).not.toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /Day 2/ }))
    expect(panel.getByText('Buy the MüzeKart')).toBeInTheDocument()
    expect(panel.getByText('₺300')).toBeInTheDocument()
  })

  it('names the palace whose ticket opens a second place (#167)', async () => {
    show({
      ...SINGLE,
      comparison: null,
      explanation: null,
      visits: [
        visit(11),
        visit(12, { effective_admission_try: '500.00' }),
        visit(13, { admission: 'shared_ticket', shared_ticket_parent_place_id: 12 }),
        visit(14),
      ],
    })
    await screen.findByRole('heading', { name: 'Cultural Istanbul' })

    const museum = stop('İstanbul Arkeoloji Müzeleri')
    expect(stop('Topkapı Palace').getByText('₺500')).toBeInTheDocument()
    expect(museum.getByText('Included')).toBeInTheDocument()
    expect(museum.getByText('Included in the ticket of Topkapı Palace')).toBeInTheDocument()
  })

  it('adds an extra charge to the visit and says when its price is not confirmed', async () => {
    const boat = (status: 'verified' | 'unverified') => ({
      code: 'boat_transfer',
      quote: { ...fee('110.00'), status },
      included_in_original_fee: false,
    })
    show({
      ...CHEAPER,
      visits: [
        visit(11, { effective_admission_try: '1000.00', additional_charges: [boat('unverified')] }),
        covered(12, { additional_charges: [boat('verified')] }),
        covered(13),
        visit(14),
      ],
    })
    await line()

    const palace = stop('Topkapı Palace')
    expect(palace.getByText('₺110')).toBeInTheDocument()
    expect(
      palace.getByText('Entry with the MüzeKart · Boat transfer ₺110, paid separately'),
    ).toBeInTheDocument()
    const other = stop('Sultan Ahmed Mosque')
    expect(other.getByText('₺1,110')).toBeInTheDocument()
    expect(other.getByText('Boat transfer ₺110 (price not confirmed)')).toBeInTheDocument()
  })

  it('names a charge of the original ticket, and one of unknown price, as such', async () => {
    const boat = (amount: string | null, included: boolean) => ({
      code: 'boat_transfer',
      quote: fee(amount),
      included_in_original_fee: included,
    })
    show({
      ...CHEAPER,
      visits: [
        visit(11, { additional_charges: [boat(null, false)] }),
        visit(12, {
          effective_admission_try: '1000.00',
          additional_charges: [boat('110.00', true)],
        }),
        covered(13),
        visit(14),
      ],
    })
    await line()

    expect(stop('Topkapı Palace').getByText('₺1,110')).toBeInTheDocument()
    expect(stop('Topkapı Palace').getByText('Includes: Boat transfer ₺110')).toBeInTheDocument()
    const unknown = stop('Sultan Ahmed Mosque')
    expect(unknown.getByText('Boat transfer: price unknown')).toBeInTheDocument()
    expect(unknown.getByText('Unknown')).toBeInTheDocument()
  })

  it('shows "At least" for a visit with known admission and an unknown extra price', async () => {
    show({
      ...CHEAPER,
      visits: [
        visit(11),
        visit(12, {
          effective_admission_try: '1000.00',
          additional_charges: [
            { code: 'boat_transfer', quote: fee(null), included_in_original_fee: false },
          ],
        }),
        covered(13),
        visit(14),
      ],
    })
    await line()

    const palace = stop('Topkapı Palace')
    expect(palace.getByText('At least ₺1,000')).toBeInTheDocument()
    expect(palace.getByText('Boat transfer: price unknown')).toBeInTheDocument()
  })

  it('does not say "Includes" for a boat transfer on a card-covered or late citizen visit', async () => {
    const boat = {
      code: 'boat_transfer',
      quote: fee('110.00'),
      included_in_original_fee: true,
    }
    show({
      ...CHEAPER,
      visits: [
        visit(11),
        covered(12, { additional_charges: [boat] }),
        visit(13, {
          admission: 'unknown',
          effective_admission_try: null,
          requires_card: true,
          additional_charges: [boat],
        }),
        visit(14),
      ],
    })
    await line()

    const daytime = stop('Topkapı Palace')
    expect(daytime.getByText('₺110')).toBeInTheDocument()
    expect(
      daytime.getByText('Entry with the MüzeKart · Boat transfer ₺110, paid separately'),
    ).toBeInTheDocument()
    expect(daytime.queryByText(/Includes:/)).not.toBeInTheDocument()

    const late = stop('İstanbul Arkeoloji Müzeleri')
    expect(late.getByText('Unknown')).toBeInTheDocument()
    expect(
      late.getByText('Entry only with the MüzeKart · Boat transfer ₺110, paid separately'),
    ).toBeInTheDocument()
    expect(late.queryByText(/Includes:/)).not.toBeInTheDocument()
  })

  it('says when the card pays only a part of the entry', async () => {
    const partly = (place_id: number, left: string) =>
      visit(place_id, { admission: 'partial_card', effective_admission_try: left })
    show({
      ...CHEAPER,
      visits: [visit(11), partly(12, '500.00'), partly(13, '0.00'), visit(14)],
    })
    await line()

    expect(stop('Topkapı Palace').getByText('₺500')).toBeInTheDocument()
    expect(
      stop('Topkapı Palace').getByText('The MüzeKart pays a part of the entry'),
    ).toBeInTheDocument()
    expect(stop('İstanbul Arkeoloji Müzeleri').getByText('With the card')).toBeInTheDocument()
  })

  it('shows totals as exact when the card pays for a place of unknown fee (FR-35)', async () => {
    show(CHEAPER) // place 13 has no fee of its own in the stored stops

    await line()
    const totals = within(screen.getByRole('region', { name: 'Trip totals' }))
    expect(totals.getByText('₺3,700')).toBeInTheDocument()
    expect(totals.getByText('₺11,300')).toBeInTheDocument()
    const first = screen.getByRole('region', { name: 'Day 1 totals' })
    expect(first).not.toHaveTextContent(/at least|at most/i)
    expect(within(first).getByText('₺2,800')).toBeInTheDocument()
    expect(within(first).getByText('₺2,300')).toBeInTheDocument() // the card and two meals
    expect(within(first).getByText('₺12,200')).toBeInTheDocument()
  })

  it('keeps "at least" for the trip and the day of an unknown admission', async () => {
    const user = show(
      {
        ...CHEAPER,
        total: { known_try: '3700.00', complete: false },
        days: [day(1, '300.00', '2800.00'), day(2, '0.00', '900.00', false)],
      },
      ['BUDGET_EXCEEDED'],
    )
    await line()

    expect(screen.getByRole('region', { name: 'Trip totals' })).toHaveTextContent(/at least/i)
    expect(screen.getByRole('region', { name: 'Day 1 totals' })).not.toHaveTextContent(/at least/i)
    await user.click(screen.getByRole('tab', { name: /Day 2/ }))
    expect(screen.getByRole('region', { name: 'Day 2 totals' })).toHaveTextContent(/at least/i)
  })

  it('says in the visit details how the planned ticket is paid (FR-55)', async () => {
    vi.mocked(getVisit).mockResolvedValue({
      ok: true,
      data: {
        date: '2026-12-26',
        arrival_minute: 599,
        departure_minute: 749,
        address: null,
        website: null,
        hours: { visit_status: 'open', status: 'verified', intervals: [], source_url: null },
        planned_cost_try: '2250.00',
        current_fee: {
          amount_try: '2250.00',
          synthetic: false,
          assumed_free: false,
          source_url: null,
        },
      } as never,
    })
    const user = show(CHEAPER)
    await line()

    await user.click(screen.getByRole('button', { name: 'Details for Topkapı Palace' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(await dialog.findByText('Entry with the MüzeKart')).toBeInTheDocument()
  })
})

it('marks a visit that an edit moved from its ticket to the card (FR-48)', () => {
  const { changes } = routeChanges(routeWith(SINGLE), routeWith(CHEAPER))

  expect(changes.get(12)?.()).toBe('₺80 → With the card')
  expect(changes.has(14)).toBe(false)
})

it('updates CardLine and CardCharge when a text edit is applied (FR-70)', async () => {
  const editText = vi.fn<TextEditClient>().mockResolvedValue({
    ok: true,
    data: {
      status: 'applied',
      route: routeWith(CHEAPER),
      changes: [{ type: 'set_budget', budget_try: '15000.00' }],
      notices: [],
    },
  })
  const user = show(SINGLE, [], editText)
  expect(await line()).toHaveTextContent('No museum card needed')
  expect(within(screen.getByRole('tabpanel')).queryByText('Buy the MüzeKart')).not.toBeInTheDocument()

  await user.type(screen.getByRole('textbox', { name: 'Describe a change' }), 'Raise budget to 15000')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))

  expect(await line()).toHaveTextContent('MüzeKart: ₺300')
  expect(within(screen.getByRole('tabpanel')).getByText('Buy the MüzeKart')).toBeInTheDocument()
})
