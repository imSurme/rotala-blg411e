import { IdentificationCardIcon } from '@phosphor-icons/react'

import type { StoredRoute } from '@/api/savedRoutes'
import { useTexts } from '@/i18n'
import { formatLira } from '@/trip/summary'

import { cardName, cardPrice, checkedDate, pricingOf } from './cardPricing'

/**
 * The museum card of the route: the cheaper option with both prices and the saving, or the card
 * that a place needs, for which no saving is claimed; with the official source of the card's price
 * and the date it was checked. Nothing while card pricing is off or no card fits the route.
 * Implements FR-70 and UC-14 (R16 #176, CR-07).
 */
export function CardLine({ route }: { route: StoredRoute }) {
  const t = useTexts().card
  const pricing = pricingOf(route)
  const explanation = pricing?.explanation
  if (!pricing || !explanation) return null
  const name = cardName(explanation.card_code)
  const quote = pricing.purchase?.quote ?? pricing.comparison?.card_quote
  const amount = (value: string | null | undefined) =>
    value == null ? undefined : formatLira(Number(value))
  const single = amount(explanation.verified_single_tickets_try)
  const option = amount(explanation.verified_card_option_try)
  const saving = amount(explanation.verified_saving_try)
  // A place that only a card opens, visited too late for it or with a card without a price.
  const unpriced = pricing.visits.some(
    (visit) => visit.requires_card && visit.effective_admission_try == null,
  )
  const cardNeeded = explanation.code !== 'single_tickets' || unpriced
  const coveredCount =
    pricing.comparison?.window.covered_place_ids.length ??
    pricing.purchase?.covered_place_ids.length
  const title = !cardNeeded ? t.notNeeded : quote ? `${name}: ${cardPrice(quote)}` : name
  const link = quote && /^https?:\/\//i.test(quote.source.source_url)
  const checked = quote?.source.checked_at
  const isPass = explanation.card_code === 'museum_pass_istanbul'
  return (
    <section className="card-line" aria-label={t.label}>
      <IdentificationCardIcon size={20} aria-hidden="true" />
      <div>
        <strong>{title}</strong>
        {/* One paragraph, so the note stays short above the days (NFR-17). */}
        <p>
          {single && option && <>{t.compared(single, name, option, coveredCount)} </>}
          {single && option && saving && <>{t.saves(saving)} </>}
          {isPass && <>{t.passValidDays} </>}
          {explanation.code === 'mandatory_card' && !unpriced && <>{t.needed} </>}
          {unpriced && <>{t.unpriced(name)} </>}
          {(link || checked) && (
            <span className="hint">
              {link && (
                <a href={quote.source.source_url} target="_blank" rel="noreferrer">
                  {t.source}
                </a>
              )}
              {link && checked && ' · '}
              {checked && t.checked(checkedDate(checked))}
            </span>
          )}
        </p>
      </div>
    </section>
  )
}

/** The card's price, once, on the day of the first visit it opens (CR-07). */
export function CardCharge({ route, dayNumber }: { route: StoredRoute; dayNumber: number }) {
  const t = useTexts().card
  const purchase = pricingOf(route)?.purchase
  if (purchase?.charge_day !== dayNumber) return null
  return (
    <p className="card-charge">
      <IdentificationCardIcon size={16} aria-hidden="true" />
      <span>{t.buy(cardName(purchase.quote.code))}</span>
      <strong>{formatLira(Number(purchase.quote.price_try))}</strong>
    </p>
  )
}
