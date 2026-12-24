import { ArrowUpRightIcon } from '@phosphor-icons/react'

import { listRoutes, type MyRoutes } from '@/api/savedRoutes'
import { routeCoverPhoto } from '@/assets/placePhoto'
import { withSession } from '@/auth/session'
import { Cover } from '@/components/layout/Destination'
import { useTexts } from '@/i18n'
import { dateRange, todayInIstanbul } from '@/trip/summary'

import { AccountSection, WhenLoaded } from './AccountSection'
import { nextTrip } from './nextTrip'
import { useAccountData, type LoadResult } from './useAccountData'

async function load(): Promise<LoadResult<MyRoutes>> {
  const { result } = await withSession(listRoutes)
  return result.ok ? { ok: true, data: result.routes } : result
}

interface TripSummaryProps {
  /** Opens a route in the route view (UC-04). */
  onOpen: (id: string) => void
  onPlanTrip: () => void
}

/**
 * The traveler's trips in short: the next saved trip with its photo and the days left, and how many
 * saved routes, drafts and days of saved routes there are. It reads the list of "My routes"
 * (FR-60), so it shows only the traveler's own routes (FR-15). Implements FR-71 (#267).
 */
export function TripSummary({ onOpen, onPlanTrip }: TripSummaryProps) {
  const t = useTexts()
  const { state, reload } = useAccountData(load)
  return (
    <AccountSection id="trips" title={t.account.trips.title}>
      <WhenLoaded state={state} reload={reload}>
        {({ saved, drafts }) => {
          const next = nextTrip(saved, todayInIstanbul())
          const title = next?.route.title ?? t.routes.savedRoute
          return (
            <>
              {next ? (
                <article className="next-trip">
                  <Cover
                    routeId={next.route.id}
                    photo={routeCoverPhoto(next.route.cover_places)}
                  />
                  <div>
                    <p className="next-trip-when">{t.account.trips.when(next.daysLeft)}</p>
                    <h3>{title}</h3>
                    <p className="hint">
                      {dateRange(next.route.start_date, next.route.day_count)} ·{' '}
                      {t.common.days(next.route.day_count)}
                    </p>
                    <button
                      type="button"
                      className="inline-link"
                      aria-label={t.account.trips.open(title)}
                      onClick={() => onOpen(next.route.id)}
                    >
                      {t.routes.open} <ArrowUpRightIcon aria-hidden="true" />
                    </button>
                  </div>
                </article>
              ) : (
                <div className="account-empty">
                  <p>{t.account.trips.none}</p>
                  <button type="button" className="secondary" onClick={onPlanTrip}>
                    {t.common.planTrip}
                  </button>
                </div>
              )}
              <dl className="account-counts">
                <Count name={t.account.trips.saved} value={saved.length} />
                <Count name={t.account.trips.drafts} value={drafts.length} />
                <Count
                  name={t.account.trips.days}
                  value={saved.reduce((sum, route) => sum + route.day_count, 0)}
                />
              </dl>
            </>
          )
        }}
      </WhenLoaded>
    </AccountSection>
  )
}

function Count({ name, value }: { name: string; value: number }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  )
}
