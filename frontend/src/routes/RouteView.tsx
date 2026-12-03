import { ArrowLeftIcon, ForkKnifeIcon, WarningIcon } from '@phosphor-icons/react'
import { useEffect, useMemo, useState, type FormEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { RouteResult, RouteStop, RouteWarning, StoredRoute } from '@/api/savedRoutes'
import { dateRange, formatDay, formatLira, tripDay } from '@/trip/summary'
import type { SubmitResult } from '@/trip/types'

import { dayPoints } from './mapPoints'
import { RouteMap } from './RouteMap'
import { warningText } from './warnings'

interface RouteViewProps {
  load: () => Promise<RouteResult>
  save: (route: StoredRoute, title: string) => Promise<SubmitResult>
  onBack: () => void
}

type ViewState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; route: StoredRoute }

/** Singular category names for a stop's line ("Place of worship · 09:06–09:51"). */
const CATEGORY_NAMES: Record<string, string> = {
  museum: 'Museum',
  palace: 'Palace',
  historic: 'Historic site',
  place_of_worship: 'Place of worship',
  viewpoint: 'Viewpoint',
  park: 'Park',
  market: 'Market',
  attraction: 'Attraction',
}

/**
 * UI-03, the route view: a stored route day by day. Each stop shows its name (or "Lunch" or
 * "Dinner"), category, planned times, the leg from the previous stop (marked when estimated), its
 * cost ("Free" or "Unknown" where so), the explanation and its warnings as text; each day and the
 * trip show their costs and travel time, and the trip its remaining budget. A draft can be saved
 * under a title; each day has its map (WBS-8.2). Implements FR-54, FR-58, FR-59, FR-60 and
 * UC-04.
 */
export function RouteView({ load, save, onBack }: RouteViewProps) {
  const [view, setView] = useState<ViewState>({ status: 'loading' })
  const [generation, setGeneration] = useState(0)

  useEffect(() => {
    let current = true
    load().then((result) => {
      if (!current) return
      if (result.ok) setView({ status: 'ready', route: result.route })
      else if (!result.loginNeeded) {
        setView({ status: 'failed', message: result.message ?? SOMETHING_WENT_WRONG })
      }
    })
    return () => {
      current = false
    }
  }, [load, generation])

  const reload = () => setGeneration((value) => value + 1)

  return (
    <main className="page route-page">
      <button type="button" className="inline-link back-link" onClick={onBack}>
        <ArrowLeftIcon size={16} aria-hidden="true" />
        Back to My routes
      </button>

      {view.status === 'loading' && (
        <p role="status" className="hint">
          Loading the route…
        </p>
      )}
      {view.status === 'failed' && (
        <p role="alert" className="form-error">
          {view.message}
        </p>
      )}
      {view.status === 'ready' && (
        <LoadedRoute
          key={`${view.route.id}:${view.route.version}`}
          route={view.route}
          save={async (title) => {
            const result = await save(view.route, title)
            if (result.ok) reload()
            return result
          }}
        />
      )}
    </main>
  )
}

function LoadedRoute({
  route,
  save,
}: {
  route: StoredRoute
  save: (title: string) => Promise<SubmitResult>
}) {
  const { trip, route: plan } = route
  const [dayIndex, setDayIndex] = useState(0)
  const day = plan.days[dayIndex]
  const days = `${trip.day_count} ${trip.day_count === 1 ? 'day' : 'days'}`
  const dates = dateRange(trip.start_date, trip.day_count)
  const incomplete = plan.warnings.some((w) => w.code === 'BUDGET_INCOMPLETE')
  const total = Number(plan.total_cost_try)
  const left = Number(trip.budget_try) - total
  const routeWarnings = plan.warnings.filter((w) => w.day == null)

  return (
    <>
      <header className="route-header">
        <div>
          <h1>{route.title ?? 'Draft'}</h1>
          <p className="hint">{dates ? `${dates} · ${days}` : days}</p>
        </div>
        {route.status === 'draft' && <SaveDraft save={save} />}
      </header>

      <section className="stats" aria-label="Trip totals">
        <Stat label="Total cost" value={atLeast(incomplete, total)} />
        <Stat label="Travel" value={duration(plan.total_travel_minutes)} />
        <Stat label={left < 0 ? 'Over budget' : 'Budget left'} value={formatLira(Math.abs(left))} />
      </section>
      <Warnings warnings={routeWarnings} />

      <div className="day-tabs" role="tablist" aria-label="Days">
        {plan.days.map((d, index) => {
          const date = tripDay(trip.start_date, d.day_number)
          return (
            <button
              key={d.day_number}
              type="button"
              role="tab"
              id={`day-tab-${d.day_number}`}
              aria-selected={index === dayIndex}
              aria-controls="day-panel"
              className="chip"
              onClick={() => setDayIndex(index)}
            >
              Day {d.day_number}
              {date && ` · ${formatDay(date)}`}
            </button>
          )
        })}
      </div>

      <section id="day-panel" role="tabpanel" aria-labelledby={`day-tab-${day.day_number}`}>
        <DayView route={route} dayNumber={day.day_number} stops={day.stops} />
      </section>
    </>
  )
}

function DayView({
  route,
  dayNumber,
  stops,
}: {
  route: StoredRoute
  dayNumber: number
  stops: RouteStop[]
}) {
  const { trip, places, route: plan } = route
  const date = tripDay(trip.start_date, dayNumber)
  const warningsOf = (position: number | null) =>
    plan.warnings.filter((w) => w.day === dayNumber && (w.position ?? null) === position)
  const costs = stops.map((stop) => stop.cost_try)
  const known = costs.reduce((sum, cost) => sum + Number(cost ?? 0), 0)
  const travel = stops.reduce((sum, stop) => sum + (stop.travel_minutes_from_previous ?? 0), 0)
  let visitNumber = 0

  const points = useMemo(() => dayPoints(route, dayNumber), [route, dayNumber])

  return (
    <>
      <RouteMap key={dayNumber} points={points} label={`Map of day ${dayNumber}`} />
      <section className="stats stats-day" aria-label={`Day ${dayNumber} totals`}>
        <Stat label="Fees and meals" value={atLeast(costs.includes(null), known)} />
        <Stat label="Travel" value={duration(travel)} />
      </section>
      <Warnings warnings={warningsOf(null)} />

      <ol className="stop-list">
        {stops.map((stop, index) => {
          const place = stop.place_id === null ? undefined : places[String(stop.place_id)]
          const name =
            stop.kind === 'meal'
              ? (stop.label ?? 'Meal')
              : (place?.name_en ?? place?.name ?? 'Place')
          const number = stop.kind === 'visit' ? ++visitNumber : null
          const stopWarnings = warningsOf(stop.position)
          const estimated = stopWarnings.some((w) => w.code === 'TRAVEL_ESTIMATED')
          const times = `${clock(stop.arrival_minute)}–${clock(stop.departure_minute)}`
          const category = place && CATEGORY_NAMES[place.category_code]
          return (
            <li key={stop.position} className="stop" aria-label={name}>
              <span className={number ? 'stop-number' : 'stop-number meal'} aria-hidden={!number}>
                {number ?? <ForkKnifeIcon size={14} weight="bold" />}
              </span>
              <div className="stop-body">
                {stop.travel_minutes_from_previous !== null && stop.travel_mode && (
                  <p className="stop-leg">
                    {leg(stop, index === 0 && !!trip.accommodation, estimated)}
                  </p>
                )}
                <div className="stop-title">
                  <h3>{name}</h3>
                  <span className="stop-cost">{cost(stop.cost_try)}</span>
                </div>
                <p className="hint">{category ? `${category} · ${times}` : times}</p>
                {stop.explanation && <p className="stop-why">{stop.explanation}</p>}
                <Warnings
                  warnings={stopWarnings.filter((w) => w.code !== 'TRAVEL_ESTIMATED')}
                  context={{ placeName: name, date: date ?? undefined }}
                />
              </div>
            </li>
          )
        })}
      </ol>
    </>
  )
}

function SaveDraft({ save }: { save: (title: string) => Promise<SubmitResult> }) {
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    const result = await save(title.trim())
    setBusy(false)
    if (!result.ok && !result.loginNeeded) {
      setError(result.fieldErrors.title ?? result.message ?? SOMETHING_WENT_WRONG)
    }
  }

  if (!open) {
    return (
      <button type="button" className="chip-button chip-primary" onClick={() => setOpen(true)}>
        Save
      </button>
    )
  }
  return (
    <form className="route-rename save-draft" onSubmit={submit} noValidate>
      <label htmlFor="draft-title" className="visually-hidden">
        Title
      </label>
      <input
        id="draft-title"
        className="input"
        value={title}
        maxLength={200}
        placeholder="e.g. Cultural Istanbul"
        autoFocus
        aria-invalid={!!error}
        aria-describedby={error ? 'draft-title-error' : undefined}
        onChange={(e) => setTitle(e.target.value)}
      />
      {error && (
        <p id="draft-title-error" className="field-error">
          {error}
        </p>
      )}
      <div className="route-actions">
        <button
          type="submit"
          className="chip-button chip-primary"
          disabled={busy || title.trim() === ''}
        >
          Save route
        </button>
        <button type="button" className="chip-button" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  )
}

function Warnings({
  warnings,
  context,
}: {
  warnings: RouteWarning[]
  context?: { placeName?: string; date?: Date }
}) {
  if (warnings.length === 0) return null
  return (
    <ul className="warnings">
      {warnings.map((warning, index) => (
        <li key={`${warning.code}-${index}`} className="warn">
          <WarningIcon size={16} aria-hidden="true" />
          <span>{warningText(warning, context)}</span>
        </li>
      ))}
    </ul>
  )
}

/** "₺4,400", or "At least ₺4,400" when an unknown cost is left out (FR-35). */
function atLeast(incomplete: boolean, amount: number): string {
  return incomplete ? `At least ${formatLira(amount)}` : formatLira(amount)
}

/** A stop's planned cost: unknown is never shown as free (BR-01). */
function cost(value: string | null): string {
  if (value === null) return 'Unknown'
  const amount = Number(value)
  return amount === 0 ? 'Free' : formatLira(amount)
}

/** "09:06"; a minute after midnight of the next night gets "(+1)". */
function clock(minute: number): string {
  const nextDay = minute >= 1440
  const m = minute % 1440
  const text = `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
  return nextDay ? `${text} (+1)` : text
}

/** "46 min", "1 h 16 min". */
function duration(minutes: number): string {
  if (minutes < 60) return `${minutes} min`
  const rest = minutes % 60
  return rest ? `${Math.floor(minutes / 60)} h ${rest} min` : `${minutes / 60} h`
}

/** "Walk 8 min", "From your accommodation · drive 25 min · estimated". */
function leg(stop: RouteStop, fromAccommodation: boolean, estimated: boolean): string {
  const mode = stop.travel_mode === 'driving' ? 'drive' : 'walk'
  const move = `${mode} ${stop.travel_minutes_from_previous} min`
  const text = fromAccommodation
    ? `From your accommodation · ${move}`
    : move[0].toUpperCase() + move.slice(1)
  return estimated ? `${text} · estimated` : text
}
