/** Price calculations with museum cards (FR-70, #176) on the route of storedRoute.ts. */
import type { StoredRoute } from '@/api/savedRoutes'

import { STORED } from './storedRoute'

export type Pricing = NonNullable<StoredRoute['route']['admission_pricing']>
type Visit = Pricing['visits'][number]

const SOURCE = { source_url: 'https://example.test/tariff', checked_at: '2026-12-22' }
const QUOTE = {
  code: 'muze_kart',
  visitor_type: 'citizen' as const,
  amount: '300.00',
  currency: 'TRY' as const,
  price_try: '300.00',
  eur_try_rate: '55.20',
  source: SOURCE,
}
export const PASS = {
  ...QUOTE,
  code: 'museum_pass_istanbul',
  visitor_type: 'foreign' as const,
  amount: '105.00',
  currency: 'EUR' as const,
  price_try: '5796.00',
}
export const WINDOW = {
  valid_from: '2026-12-26T10:00:00+03:00',
  valid_until: '2027-12-26T10:00:00+03:00',
  inclusive_end: false,
  charge_day: 1,
  covered_place_ids: [12, 13],
}

export const fee = (amount: string | null): Visit['original_fee'] => ({
  amount_try: amount,
  status: amount === null ? 'unknown' : 'verified',
  visitor_type: 'citizen',
  amount,
  currency: 'TRY',
  eur_try_rate: null,
  source: SOURCE,
})

export function visit(place_id: number, over: Partial<Visit> = {}): Visit {
  return {
    place_id,
    day_number: place_id === 14 ? 2 : 1,
    position: 1,
    original_fee: fee('2250.00'),
    admission: 'single_ticket',
    effective_admission_try: '0.00',
    shared_ticket_parent_place_id: null,
    coverage_source: null,
    remaining_admission_quote: null,
    additional_charges: [],
    legacy_fee: false,
    requires_card: false,
    ...over,
  }
}
export const covered = (place_id: number, over: Partial<Visit> = {}) =>
  visit(place_id, { admission: 'card', effective_admission_try: '0.00', ...over })

export const day = (day_number: number, card: string, known: string, complete = true) => ({
  day_number,
  transport_try: '500.00',
  meal_try: day_number === 1 ? '2000.00' : '0.00',
  card_charge_try: card,
  total: { known_try: known, complete },
})

/** The card is cheaper: 2,450 TL of single tickets for 300 TL. */
export const CHEAPER: Pricing = {
  version: 1,
  visitor_type: 'citizen',
  selected_option: 'card',
  mandatory: false,
  visits: [visit(11), covered(12), covered(13), visit(14, { effective_admission_try: '400.00' })],
  comparison: {
    card_quote: QUOTE,
    window: WINDOW,
    verified_single_tickets_try: '2450.00',
    verified_card_option_try: '300.00',
    verified_saving_try: '2150.00',
  },
  purchase: { ...WINDOW, quote: QUOTE },
  days: [day(1, '300.00', '2800.00'), day(2, '0.00', '900.00')],
  total: { known_try: '3700.00', complete: true },
  explanation: {
    code: 'card_cheaper',
    card_code: 'muze_kart',
    card_price_try: '300.00',
    verified_single_tickets_try: '2450.00',
    verified_card_option_try: '300.00',
    verified_saving_try: '2150.00',
  },
}

export const SINGLE: Pricing = {
  ...CHEAPER,
  selected_option: 'single_tickets',
  visits: [
    visit(11),
    visit(12, { effective_admission_try: '80.00' }),
    visit(13, { effective_admission_try: '180.00' }),
    visit(14, { effective_admission_try: '400.00' }),
  ],
  comparison: {
    ...CHEAPER.comparison!,
    verified_single_tickets_try: '260.00',
    verified_saving_try: null,
  },
  purchase: null,
  days: [day(1, '0.00', '2760.00'), day(2, '0.00', '900.00')],
  total: { known_try: '3660.00', complete: true },
  explanation: {
    ...CHEAPER.explanation!,
    code: 'single_tickets',
    verified_single_tickets_try: '260.00',
    verified_saving_try: null,
  },
}

export const MANDATORY: Pricing = {
  ...CHEAPER,
  mandatory: true,
  comparison: null,
  visits: CHEAPER.visits.map((v) => (v.place_id === 13 ? { ...v, requires_card: true } : v)),
  explanation: {
    code: 'mandatory_card',
    card_code: 'muze_kart',
    card_price_try: '300.00',
    verified_single_tickets_try: null,
    verified_card_option_try: null,
    verified_saving_try: null,
  },
}

/** The stored route with `pricing`; its own warnings about unknown fees are gone. */
export function routeWith(pricing: Pricing | null, warnings: string[] = []): StoredRoute {
  return {
    ...STORED,
    route: {
      ...STORED.route,
      warnings: warnings.map((code) => ({ code, day: null, position: null })),
      admission_pricing: pricing,
    },
  }
}
