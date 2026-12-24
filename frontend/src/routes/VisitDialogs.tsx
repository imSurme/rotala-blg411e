import { CalendarBlankIcon, ClockIcon, MapPinIcon, TicketIcon } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import { Dialog } from '@/components/ui/Dialog'
import { placePhotoInfo } from '@/assets/placePhoto'
import type { StoredRoute } from '@/api/savedRoutes'
import { getVisit, searchPlaces, type Match, type Problem, type Details } from '@/api/visits'
import { messageText, placeName, useTexts } from '@/i18n'
import { formatFullDay, tripDay } from '@/trip/summary'
import { INTERESTS } from '@/trip/types'
import { FavoriteButton } from './FavoriteButton'
import { PlaceCommunity } from './PlaceCommunity'
import { stopPayment } from './cardPricing'
import { clock, cost } from './visitFormat'

type Props = { route: StoredRoute; close: () => void; reload: () => void }

function Link({ url, label }: { url: string | null; label: string }) {
  if (!url || !/^https?:\/\//i.test(url)) return null
  return (
    <a target="_blank" rel="noreferrer" href={url}>
      {label}
    </a>
  )
}
export function Refusal({ error, reload }: { error: Problem; reload: () => void }) {
  const t = useTexts()
  return (
    <p role="alert" className="form-error">
      {messageText(error.message)}{' '}
      {error.reload && (
        <button className="inline-link" type="button" onClick={reload}>
          {t.common.reload}
        </button>
      )}
    </p>
  )
}

/** FR-55, FR-57. The saved visit's price can differ from the current one. */
export function VisitDialog({ route, id, close, reload }: Props & { id: number }) {
  const t = useTexts()
  const [detail, show] = useState<Details>()
  const [error, fail] = useState<Problem>()
  const [brokenSrc, setBrokenSrc] = useState<string>()
  const place = route.places[id],
    name = placeName(place)
  const day = detail && tripDay(detail.date, 1)
  const payment = stopPayment(route, id)
  const photo = placePhotoInfo(name) ?? placePhotoInfo(place.name)
  const showPhoto = photo != null && brokenSrc !== photo.src
  useEffect(() => {
    let current = true
    getVisit(route, id).then((r) => {
      if (current) {
        if (r.ok) show(r.data)
        else fail(r)
      }
    })
    return () => {
      current = false
    }
  }, [route, id])
  return (
    <Dialog title={name} onDismiss={close}>
      {showPhoto && (
        <figure className="detail-photo-wrap">
          <img
            className="detail-photo"
            alt=""
            src={photo.src}
            loading="lazy"
            decoding="async"
            onError={() => setBrokenSrc(photo.src)}
          />
          {photo.requiresCredit && (
            <figcaption className="hint photo-credit">
              {t.visit.photoCredit(photo.artist, photo.license)}{' '}
              <Link url={photo.sourceUrl} label={t.visit.photoSource} />
            </figcaption>
          )}
        </figure>
      )}
      {error ? (
        <Refusal error={error} reload={reload} />
      ) : !detail ? (
        <p role="status">{t.visit.loading}</p>
      ) : (
        <div className="facts">
          <div className="fact">
            <CalendarBlankIcon size={20} aria-hidden="true" />
            <div>
              <strong>{day ? formatFullDay(day) : detail.date}</strong>
              <p className="hint">
                {clock(detail.arrival_minute)}–{clock(detail.departure_minute)} ·{' '}
                {t.visit.istanbulTime}
              </p>
            </div>
          </div>
          <div className="fact">
            <MapPinIcon size={20} aria-hidden="true" />
            <div>
              <p>{detail.address || t.visit.noAddress}</p>
              <Link url={detail.website} label={t.visit.website} />
            </div>
          </div>
          <div className="fact">
            <ClockIcon size={20} aria-hidden="true" />
            <div>
              <h3>{t.visit.hours}</h3>
              <p>
                <span className="hours-status" data-status={detail.hours.visit_status}>
                  {t.visit.status[detail.hours.visit_status]}
                </span>
                {' · '}
                {t.visit.source[detail.hours.status]}
              </p>
              {detail.hours.visit_status === 'closed' && detail.hours.intervals.length === 0 && (
                <p>{t.visit.closedDay}</p>
              )}
              {detail.hours.intervals.map((i, n) => (
                <p key={n}>
                  {clock(i.opens_minute)}–{clock(i.closes_minute)}
                  {i.last_entry_minute != null
                    ? ' · ' + t.visit.lastEntry(clock(i.last_entry_minute))
                    : ''}
                </p>
              ))}
              <Link url={detail.hours.source_url} label={t.visit.hoursSource} />
            </div>
          </div>
          <div className="fact">
            <TicketIcon size={20} aria-hidden="true" />
            <div>
              <h3>{t.visit.fee}</h3>
              <p>{t.visit.plannedCost(cost(detail.planned_cost_try))}</p>
              {payment && <p>{payment}</p>}
              <p>
                {t.visit.currentFee(cost(detail.current_fee.amount_try))}{' '}
                {detail.current_fee.synthetic && ' · ' + t.visit.synthetic}{' '}
                {detail.current_fee.assumed_free && ' · ' + t.visit.assumedFree}
              </p>
              <Link url={detail.current_fee.source_url} label={t.visit.priceSource} />
            </div>
          </div>
          <FavoriteButton placeId={id} isActive={place.is_active} />
          <PlaceCommunity placeId={id} isActive={place.is_active} />
        </div>
      )}
      <p className="hint">
        © <Link url="https://www.openstreetmap.org/copyright" label={t.common.osmContributors} />
      </p>
    </Dialog>
  )
}

/** FR-52. Offer active, unvisited places, one search mode at a time. */
export function AddVisit({
  route,
  day,
  close,
  reload,
  add,
  problem,
  busy,
  query: initial = '',
  onSearch,
}: Props & {
  day: number
  /** The name to start with, e.g. the one a text edit could not match. */
  query?: string
  /** A new search starts: the last refusal is about another place. */
  onSearch: () => void
  add: (place: number, day: number) => void
  problem?: Problem
  busy: boolean
}) {
  const t = useTexts()
  const [query, setQuery] = useState(initial),
    [category, setCategory] = useState(''),
    [target, setTarget] = useState(day)
  const [results, list] = useState<Match[]>(),
    [error, fail] = useState<Problem>(),
    [searching, wait] = useState(false)
  async function search(e: FormEvent) {
    e.preventDefault()
    if (searching || (!query.trim() && !category)) return
    wait(true)
    list(undefined)
    fail(undefined)
    onSearch()
    const r = await searchPlaces(route, category ? { category } : { q: query.trim() })
    wait(false)
    // `places` also names required places left out of the timeline (FR-41): those can be added.
    const visited = new Set(route.route.days.flatMap((d) => d.stops.map((s) => s.place_id)))
    if (r.ok) list(r.data.places.filter((place) => !visited.has(place.id)))
    else fail(r)
  }
  return (
    <Dialog title={t.common.addPlace} onDismiss={close}>
      <form className="find" onSubmit={search}>
        <label className="field">
          {t.search.name}
          <input
            className="input"
            value={query}
            disabled={searching || busy}
            onChange={(e) => {
              setQuery(e.target.value)
              setCategory('')
              list(undefined)
            }}
          />
        </label>
        <label className="field">
          {t.search.orCategory}
          <select
            className="input"
            value={category}
            disabled={searching || busy}
            onChange={(e) => {
              setCategory(e.target.value)
              setQuery('')
              list(undefined)
            }}
          >
            <option value="">{t.search.chooseCategory}</option>
            {INTERESTS.map((i) => (
              <option value={i} key={i}>
                {t.categories[i]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          {t.search.addToDay}
          <select
            className="input"
            value={target}
            disabled={busy}
            onChange={(e) => setTarget(Number(e.target.value))}
          >
            {route.route.days.map((d) => (
              <option value={d.day_number} key={d.day_number}>
                {t.common.day(d.day_number)}
              </option>
            ))}
          </select>
        </label>
        <button
          className="chip-button chip-primary"
          disabled={busy || searching || !(query.trim() || category)}
        >
          {searching ? t.search.searching : t.search.search}
        </button>
      </form>
      {busy && <p role="status">{t.route.pending.add}</p>}
      {results?.length ? (
        <p className="hint">
          © <Link url="https://www.openstreetmap.org/copyright" label={t.common.osmContributors} />
        </p>
      ) : null}
      {(error || problem) && <Refusal error={(error ?? problem)!} reload={reload} />}
      {results?.length === 0 && <p role="status">{t.search.nothing}</p>}
      {results?.map((place) => (
        <div key={place.id} className="found">
          <div>
            <strong>{placeName(place)}</strong>
            <p className="hint">{place.district}</p>
          </div>
          <button
            type="button"
            disabled={busy}
            className="chip-button"
            aria-label={t.search.addNamed(placeName(place))}
            onClick={() => add(place.id, target)}
          >
            {t.search.add}
          </button>
        </div>
      ))}
    </Dialog>
  )
}
