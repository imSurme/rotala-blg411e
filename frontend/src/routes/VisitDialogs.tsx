import { useEffect, useState, type FormEvent } from 'react'
import { Dialog } from '@/components/ui/Dialog'
import { placePhoto } from '@/assets/placePhoto'
import type { StoredRoute } from '@/api/savedRoutes'
import { getVisit, searchPlaces, type Match, type Problem, type Details } from '@/api/visits'
import { INTERESTS } from '@/trip/types'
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
  return (
    <p role="alert" className="form-error">
      {error.message}{' '}
      {error.reload && (
        <button className="inline-link" type="button" onClick={reload}>
          Reload
        </button>
      )}
    </p>
  )
}

/** FR-55, FR-57. The saved visit's price can differ from the current one. */
export function VisitDialog({ route, id, close, reload }: Props & { id: number }) {
  const [detail, show] = useState<Details>()
  const [error, fail] = useState<Problem>()
  const place = route.places[id],
    name = place.name_en ?? place.name
  const photo = placePhoto(name) ?? placePhoto(place.name)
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
      {photo && <img className="detail-photo" alt="" src={photo} />}
      {error ? (
        <Refusal error={error} reload={reload} />
      ) : !detail ? (
        <p role="status">Loading visit…</p>
      ) : (
        <div className="facts">
          <p>
            {detail.date} · {clock(detail.arrival_minute)}–{clock(detail.departure_minute)} ·
            Istanbul time
          </p>
          <p>
            {detail.address || 'Address unavailable'} <Link url={detail.website} label="Website" />
          </p>
          <h3>Opening hours</h3>
          <p>
            {detail.hours.visit_status === 'open'
              ? 'Open at your visit'
              : detail.hours.visit_status === 'closed'
                ? 'Closed at your visit'
                : 'Visit hours unknown'}{' '}
            ·{' '}
            {
              {
                verified: 'Verified',
                osm: 'OpenStreetMap',
                default: 'Category estimate',
                unknown: 'Unverified',
              }[detail.hours.status]
            }
          </p>
          {detail.hours.visit_status === 'closed' && detail.hours.intervals.length === 0 && (
            <p>Closed on this day</p>
          )}
          {detail.hours.intervals.map((i, n) => (
            <p key={n}>
              {clock(i.opens_minute)}–{clock(i.closes_minute)}
              {i.last_entry_minute != null ? ' · Last entry ' + clock(i.last_entry_minute) : ''}
            </p>
          ))}
          <Link url={detail.hours.source_url} label="Hours source" />
          <h3>Entry fee</h3>
          <p>Planned cost · {cost(detail.planned_cost_try)}</p>
          <p>
            Current fee · {cost(detail.current_fee.amount_try)}{' '}
            {detail.current_fee.synthetic && ' · Synthetic estimate'}{' '}
            {detail.current_fee.assumed_free && ' · Assumed free, check before visiting'}
          </p>
          <Link url={detail.current_fee.source_url} label="Price source" />
        </div>
      )}
      <p className="hint">
        © <Link url="https://www.openstreetmap.org/copyright" label="OpenStreetMap contributors" />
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
    if (r.ok) list(r.data.places.filter((place) => !route.places[place.id]))
    else fail(r)
  }
  return (
    <Dialog title="Add a place" onDismiss={close}>
      <form className="find" onSubmit={search}>
        <label className="field">
          Place name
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
          Or choose a category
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
            <option value="">Choose category</option>
            {INTERESTS.map((i) => (
              <option value={i.value} key={i.value}>
                {i.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Add to day
          <select
            className="input"
            value={target}
            disabled={busy}
            onChange={(e) => setTarget(Number(e.target.value))}
          >
            {route.route.days.map((d) => (
              <option value={d.day_number} key={d.day_number}>
                Day {d.day_number}
              </option>
            ))}
          </select>
        </label>
        <button
          className="chip-button chip-primary"
          disabled={busy || searching || !(query.trim() || category)}
        >
          {searching ? 'Searching…' : 'Search'}
        </button>
      </form>
      {busy && <p role="status">Adding visit…</p>}
      {results?.length ? (
        <p className="hint">
          ©{' '}
          <Link url="https://www.openstreetmap.org/copyright" label="OpenStreetMap contributors" />
        </p>
      ) : null}
      {(error || problem) && <Refusal error={(error ?? problem)!} reload={reload} />}
      {results?.length === 0 && (
        <p role="status">No new places found. Try another name or category.</p>
      )}
      {results?.map((place) => (
        <div key={place.id} className="found">
          <div>
            <strong>{place.name_en ?? place.name}</strong>
            <p className="hint">{place.district}</p>
          </div>
          <button
            type="button"
            disabled={busy}
            className="chip-button"
            aria-label={'Add ' + (place.name_en ?? place.name)}
            onClick={() => add(place.id, target)}
          >
            Add
          </button>
        </div>
      ))}
    </Dialog>
  )
}
