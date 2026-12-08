import { ArrowLeftIcon, ForkKnifeIcon, WarningIcon } from '@phosphor-icons/react'
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { RouteResult, RouteStop, RouteWarning, StoredRoute } from '@/api/savedRoutes'
import { dateRange, formatDay, formatLira, tripDay } from '@/trip/summary'

import { dayPoints } from './mapPoints'
import { RouteMap } from './RouteMap'
import { warningText } from './warnings'

interface RouteViewProps {
  load: () => Promise<RouteResult>
  /** Saves a draft under a title; the answer is the saved route. */
  save: (route: StoredRoute, title: string) => Promise<RouteResult>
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
 * trip show their costs and travel time, and the trip its remaining budget. While a fee is
 * unknown, costs are lower bounds and the budget is never shown as kept (FR-35). A draft can be
 * saved under a title; each day has its map (WBS-8.2). Implements FR-35, FR-54, FR-58, FR-59,
 * FR-60 and UC-04.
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

  function reload() {
    setView({ status: 'loading' })
    setGeneration((value) => value + 1)
  }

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
        <div role="alert" className="form-error routes-problem">
          <span>{view.message}</span>
          <button type="button" className="inline-link" onClick={reload}>
            Try again
          </button>
        </div>
      )}
      {view.status === 'ready' && (
        <LoadedRoute
          key={`${view.route.id}:${view.route.version}`}
          route={view.route}
          onReload={reload}
          save={async (title) => {
            const result = await save(view.route, title)
            if (result.ok) setView({ status: 'ready', route: result.route })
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
  onReload,
}: {
  route: StoredRoute
  save: (title: string) => Promise<RouteResult>
  onReload: () => void
}) {
  const { trip, route: plan } = route
  const [dayIndex, setDayIndex] = useState(0)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const day = plan.days[dayIndex]
  const days = `${trip.day_count} ${trip.day_count === 1 ? 'day' : 'days'}`
  const dates = dateRange(trip.start_date, trip.day_count)
  const warnings = plan.warnings ?? []
  // A fee the plan could not price makes every sum a lower bound (FR-35).
  const incomplete =
    warnings.some((w) => w.code === 'BUDGET_INCOMPLETE') ||
    plan.days.some((d) => d.stops.some((stop) => stop.cost_try == null))
  const total = kurus(plan.total_cost_try)
  const left = kurus(trip.budget_try) - total
  const routeWarnings = warnings.filter((w) => w.day == null)

  /** Arrow keys, Home and End move between the days, as in a tab list (NFR-20). */
  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    const last = plan.days.length - 1
    const next = {
      ArrowRight: dayIndex === last ? 0 : dayIndex + 1,
      ArrowLeft: dayIndex === 0 ? last : dayIndex - 1,
      Home: 0,
      End: last,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setDayIndex(next)
    tabs.current[next]?.focus()
  }

  return (
    <>
      <header className="route-header">
        <div>
          <h1>{route.title ?? 'Draft'}</h1>
          <p className="hint">{dates ? `${dates} · ${days}` : days}</p>
        </div>
        {route.status === 'draft' && <SaveDraft save={save} onReload={onReload} />}
      </header>

      <section className="stats" aria-label="Trip totals">
        <Stat label="Total cost" value={bound(incomplete && 'At least', total)} />
        <Stat label="Travel" value={duration(plan.total_travel_minutes)} />
        {left < 0 ? (
          <Stat label="Over budget" value={bound(incomplete && 'At least', -left)} />
        ) : (
          <Stat label="Budget left" value={bound(incomplete && 'At most', left)} />
        )}
      </section>
      <Warnings warnings={routeWarnings} />

      <div className="day-tabs" role="tablist" aria-label="Days">
        {plan.days.map((d, index) => (
          <button
            key={d.day_number}
            ref={(element) => {
              tabs.current[index] = element
            }}
            type="button"
            role="tab"
            id={`day-tab-${d.day_number}`}
            aria-selected={index === dayIndex}
            aria-controls="day-panel"
            tabIndex={index === dayIndex ? 0 : -1}
            className="chip"
            onClick={() => setDayIndex(index)}
            onKeyDown={onTabKey}
          >
            {dayName(trip.start_date, d.day_number)}
          </button>
        ))}
      </div>

      <section id="day-panel" role="tabpanel" aria-labelledby={`day-tab-${day.day_number}`}>
        <h2 className="visually-hidden">{dayName(trip.start_date, day.day_number)}</h2>
        <DayView route={route} dayNumber={day.day_number} stops={day.stops} />
      </section>
    </>
  )
}

/** "Day 2 · Sun 27 Dec". */
function dayName(startDate: string, dayNumber: number): string {
  const date = tripDay(startDate, dayNumber)
  return date ? `Day ${dayNumber} · ${formatDay(date)}` : `Day ${dayNumber}`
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
  const warningsOf = (position: number | null) =>
    (plan.warnings ?? []).filter((w) => w.day === dayNumber && (w.position ?? null) === position)
  const unknownCost = stops.some((stop) => stop.cost_try == null)
  const known = stops.reduce((sum, stop) => sum + kurus(stop.cost_try ?? '0'), 0)
  const travel = stops.reduce((sum, stop) => sum + (stop.travel_minutes_from_previous ?? 0), 0)
  // The day starts at the accommodation; a meal there has no leg, so the first leg leaves from it.
  const firstLeg = stops.findIndex((stop) => stop.travel_minutes_from_previous != null)
  let visitNumber = 0

  const points = useMemo(() => dayPoints(route, dayNumber), [route, dayNumber])

  return (
    <>
      <RouteMap key={dayNumber} points={points} label={`Map of day ${dayNumber}`} />
      <div className="day-list">
        <section className="stats stats-day" aria-label={`Day ${dayNumber} totals`}>
          <Stat label="Fees and meals" value={bound(unknownCost && 'At least', known)} />
          <Stat label="Travel" value={duration(travel)} />
        </section>
        <Warnings warnings={warningsOf(null)} />

        <ol className="stop-list">
          {stops.map((stop, index) => {
            const place = stop.place_id == null ? undefined : places[String(stop.place_id)]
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
                  {stop.travel_minutes_from_previous != null && stop.travel_mode && (
                    <p className="stop-leg">
                      {leg(stop, index === firstLeg && !!trip.accommodation, estimated)}
                    </p>
                  )}
                  <div className="stop-title">
                    <h3>{name}</h3>
                    <span className="stop-cost">{cost(stop.cost_try ?? null)}</span>
                  </div>
                  <p className="hint">{category ? `${category} · ${times}` : times}</p>
                  {stop.explanation && <p className="stop-why">{stop.explanation}</p>}
                  <Warnings
                    warnings={stopWarnings.filter((w) => w.code !== 'TRAVEL_ESTIMATED')}
                    placeName={name}
                  />
                </div>
              </li>
            )
          })}
        </ol>
      </div>
    </>
  )
}

/** A refusal of the save that is not about the title: a reload shows the route as it is now. */
interface Problem {
  message: string
  reload: boolean
}

function SaveDraft({
  save,
  onReload,
}: {
  save: (title: string) => Promise<RouteResult>
  onReload: () => void
}) {
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [titleError, setTitleError] = useState<string>()
  const [problem, setProblem] = useState<Problem>()
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setTitleError(undefined)
    setProblem(undefined)
    const result = await save(title.trim())
    setBusy(false)
    if (result.ok || result.loginNeeded) return
    if (result.fieldErrors.title) setTitleError(result.fieldErrors.title)
    else {
      setProblem({
        message: result.message ?? SOMETHING_WENT_WRONG,
        reload: !!(result.conflict || result.notFound),
      })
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
        aria-invalid={!!titleError}
        aria-describedby={titleError ? 'draft-title-error' : undefined}
        onChange={(e) => setTitle(e.target.value)}
      />
      {titleError && (
        <p id="draft-title-error" className="field-error">
          {titleError}
        </p>
      )}
      {problem && (
        <div role="alert" className="form-error routes-problem">
          <span>{problem.message}</span>
          {problem.reload && (
            <button type="button" className="inline-link" onClick={onReload}>
              Reload
            </button>
          )}
        </div>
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

function Warnings({ warnings, placeName }: { warnings: RouteWarning[]; placeName?: string }) {
  if (warnings.length === 0) return null
  return (
    <ul className="warnings">
      {warnings.map((warning, index) => (
        <li key={`${warning.code}-${index}`} className="warn">
          <WarningIcon size={16} aria-hidden="true" />
          <span>{warningText(warning, { placeName })}</span>
        </li>
      ))}
    </ul>
  )
}

/** A decimal amount of lira in kuruş, so sums are exact (NFR-28). */
function kurus(amount: string): number {
  return Math.round(Number(amount) * 100)
}

/** "₺4,400", or "At least ₺4,400" when an unknown cost is left out (FR-35). */
function bound(qualifier: string | false, amountInKurus: number): string {
  const text = formatLira(amountInKurus / 100)
  return qualifier ? `${qualifier} ${text}` : text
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
  const move = `${mode} ${duration(stop.travel_minutes_from_previous ?? 0)}`
  const text = fromAccommodation
    ? `From your accommodation · ${move}`
    : move[0].toUpperCase() + move.slice(1)
  return estimated ? `${text} · estimated` : text
}
