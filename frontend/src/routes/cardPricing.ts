import type { StoredRoute } from '@/api/savedRoutes'
import { placeName, texts } from '@/i18n'
import { formatDayMonth, formatLira, tripDay } from '@/trip/summary'

import { cost, kurus } from './visitFormat'

/** The route's price calculation with museum cards, shared tickets and extra charges (FR-70). */
export type Pricing = NonNullable<StoredRoute['route']['admission_pricing']>
type VisitPricing = Pricing['visits'][number]

/** Undefined while card pricing is off: the page then uses the stops' own fees. */
export const pricingOf = (route: StoredRoute): Pricing | undefined =>
  route.route.admission_pricing ?? undefined

const visitPricing = (route: StoredRoute, placeId: number | null | undefined) =>
  placeId == null ? undefined : pricingOf(route)?.visits.find((v) => v.place_id === placeId)

export function cardName(code: string): string {
  const t = texts().card
  return Object.prototype.hasOwnProperty.call(t.names, code)
    ? (t.names as Record<string, string>)[code]
    : t.anyCard
}

/** "₺300", or "₺5,796 (€105)" for a card sold in euro (NFR-31). */
export function cardPrice(quote: NonNullable<Pricing['purchase']>['quote']): string {
  const lira = formatLira(Number(quote.price_try))
  if (quote.currency !== 'EUR') return lira
  const euro = Number(quote.amount)
  const digits = Number.isInteger(euro) ? 0 : 2
  const amount = euro.toLocaleString(texts().locale, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  return `${lira} (€${amount})`
}

/** "22 Dec 2026". */
export function checkedDate(date: string): string {
  const day = tripDay(date, 1)
  return day ? `${formatDayMonth(day)} ${day.getFullYear()}` : date
}

/**
 * The costs of the route and of its days in kuruş, and whether one is not known. From the card
 * calculation when there is one: the card can pay for a place of unknown fee (FR-35, FR-70).
 */
export function routeCosts(route: StoredRoute) {
  const pricing = pricingOf(route)
  const { route: plan, day_totals } = route
  if (pricing)
    return {
      total: kurus(pricing.total.known_try),
      transport: pricing.days.reduce((sum, d) => sum + kurus(d.transport_try), 0),
      unknown: !pricing.total.complete,
      days: pricing.days.map((d) => ({
        total: kurus(d.total.known_try),
        transport: kurus(d.transport_try),
        unknown: !d.total.complete,
      })),
    }
  const days = day_totals.map((d, i) => ({
    total: kurus(d.cost_try),
    transport: kurus(d.transport_try),
    unknown: plan.days[i]?.stops.some((s) => s.cost_try == null) ?? false,
  }))
  return {
    total: kurus(plan.total_cost_try),
    transport: kurus(route.transport_try),
    unknown:
      (plan.warnings ?? []).some((w) => w.code === 'BUDGET_INCOMPLETE') ||
      days.some((d) => d.unknown),
    days,
  }
}

/**
 * What the traveler pays at a stop: the admission that is left with a card or a shared ticket,
 * plus its extra charges (FR-70, #167). The card itself is charged once, on its own line.
 */
export function stopCost(
  route: StoredRoute,
  stop: { place_id?: number | null; cost_try?: string | null },
): string {
  const visit = visitPricing(route, stop.place_id)
  if (!visit) return cost(stop.cost_try ?? null)
  const charges = visit.additional_charges ?? []
  const amounts = [visit.effective_admission_try, ...charges.map((c) => c.quote.amount_try)]
  const known = amounts.filter((amount): amount is string => amount != null)
  // In kuruş, so the sum is exact (NFR-28).
  const total = known.reduce((sum, amount) => sum + kurus(amount), 0) / 100
  if (amounts.some((amount) => amount == null)) {
    // Match day totals when the admission is known and only an extra charge has no price.
    if (visit.effective_admission_try != null && total > 0)
      return texts().route.atLeast(formatLira(total))
    return cost(null)
  }
  if (total > 0) return formatLira(total)
  const t = texts().card
  if (visit.admission === 'card' || visit.admission === 'partial_card') return t.withCard
  return visit.admission === 'shared_ticket' ? t.included : cost('0')
}

function admissionText(route: StoredRoute, visit: VisitPricing): string | undefined {
  const t = texts().card
  const pricing = pricingOf(route)
  const code = pricing?.purchase?.quote.code ?? pricing?.explanation?.card_code ?? ''
  if (visit.admission === 'card') return t.entryWith(cardName(code))
  if (visit.admission === 'partial_card') return t.partWith(cardName(code))
  if (visit.admission === 'shared_ticket') {
    const parent = route.places[String(visit.shared_ticket_parent_place_id)]
    return parent ? t.sharedWith(placeName(parent)) : t.included
  }
  return visit.requires_card && visit.effective_admission_try == null
    ? t.onlyWith(cardName(code))
    : undefined
}

/** "Entry with the MüzeKart · Boat transfer ₺110": how the visit is paid, if not by a ticket. */
export function stopPayment(
  route: StoredRoute,
  placeId: number | null | undefined,
): string | undefined {
  const visit = visitPricing(route, placeId)
  if (!visit) return undefined
  const t = texts().card
  const charges = (visit.additional_charges ?? []).map((charge) => {
    const { quote } = charge
    const name = Object.prototype.hasOwnProperty.call(t.charges, charge.code)
      ? (t.charges as Record<string, string>)[charge.code]
      : t.otherCharge
    if (quote.amount_try == null) return t.priceUnknown(name)
    const price = `${name} ${cost(quote.amount_try)}`
    // Only wrap with "Includes:" when the displayed stop cost bundles a positive admission fee.
    const bundled =
      charge.included_in_original_fee &&
      visit.effective_admission_try != null &&
      kurus(visit.effective_admission_try) > 0
    const withCard =
      visit.admission === 'card' ||
      visit.admission === 'partial_card' ||
      (visit.requires_card && visit.effective_admission_try == null)
    const text = bundled ? t.includes(price) : withCard ? t.paidSeparately(price) : price
    return quote.status === 'verified' ? text : t.notConfirmed(text)
  })
  return [admissionText(route, visit), ...charges].filter(Boolean).join(' · ') || undefined
}
