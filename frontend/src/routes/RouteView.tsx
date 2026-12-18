import { GlassLens, GlassLayer } from '@/components/ui/glass'
import { useCoverFlight } from '@/motion/coverFlight'
import { useRouteMotion } from '@/motion/useRouteMotion'
import { routeChanges, type ChangeLabel } from './routeChanges'
import { useSheet } from './useSheet'
import {
  ArrowLeftIcon,
  ForkKnifeIcon,
  WarningIcon,
  ArrowUpIcon,
  ArrowDownIcon,
  TrashIcon,
  PlusIcon,
  CaretRightIcon,
} from '@phosphor-icons/react'
import { editByText } from '@/api/textEdits'
import { changeVisit, type Change, type Problem } from '@/api/visits'
import { placePhoto } from '@/assets/placePhoto'
import { Cover } from '@/components/layout/Destination'
import { InterestIcon } from '@/trip/icons'
import { TextEditor, type TextEditClient } from './TextEditor'
import { VisitDialog, AddVisit, Refusal } from './VisitDialogs'
import { clock, cost } from './visitFormat'
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { RouteResult, RouteStop, RouteWarning, StoredRoute } from '@/api/savedRoutes'
import { messageText, placeName, texts, useLanguage, useTexts, type Texts } from '@/i18n'
import {
  dateRange,
  formatDayMonth,
  formatLira,
  formatLongDay,
  formatWeekday,
  tripDay,
} from '@/trip/summary'

import { dayPoints } from './mapPoints'
import { RouteMap } from './RouteMap'
import { warningText } from './warnings'

interface RouteViewProps {
  load: () => Promise<RouteResult>
  /** Saves a draft under a title; the answer is the saved route. */
  save: (route: StoredRoute, title: string) => Promise<RouteResult>
  /** Edits the route with a sentence; tests replace it. */
  editText?: TextEditClient
  onBack: () => void
}

type ViewState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; route: StoredRoute }

/**
 * UI-03, the route view: a stored route day by day. Each stop shows its name (or "Lunch" or
 * "Dinner"), category, planned times, the leg from the previous stop (marked when estimated), its
 * cost ("Free" or "Unknown" where so), the explanation and its warnings as text; each day and the
 * trip show their costs and travel time, and the trip its remaining budget. While a fee is
 * unknown, costs are lower bounds and the budget is never shown as kept (FR-35). A draft can be
 * saved under a title; each day has its map (WBS-8.2). Implements FR-35, FR-54, FR-58, FR-59,
 * FR-60 and UC-04.
 */
export function RouteView({ load, save, onBack, editText = editByText }: RouteViewProps) {
  const t = useTexts()
  const takeOff = useCoverFlight()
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
      <button
        type="button"
        className="inline-link back-link"
        onClick={(e) => {
          if (view.status === 'ready')
            takeOff(
              e.currentTarget.parentElement?.querySelector<HTMLImageElement>(
                '.route-header .cover',
              ) ?? null,
              view.route.id,
              false,
            )
          onBack()
        }}
      >
        <ArrowLeftIcon size={16} aria-hidden="true" />
        {t.route.back}
      </button>

      {view.status === 'loading' && (
        <p role="status" className="hint">
          {t.common.loadingRoute}
        </p>
      )}
      {view.status === 'failed' && (
        <div role="alert" className="form-error routes-problem">
          <span>{messageText(view.message)}</span>
          <button type="button" className="inline-link" onClick={reload}>
            {t.common.tryAgain}
          </button>
        </div>
      )}
      {view.status === 'ready' && (
        <LoadedRoute
          key={view.route.id}
          apply={(route) => setView({ status: 'ready', route })}
          editText={editText}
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

/** UI-03. Preserve navigation across a version change (FR-44, FR-50–59, FR-63). */
function LoadedRoute({
  route,
  save,
  onReload,
  apply,
  editText,
}: {
  route: StoredRoute
  save: (title: string) => Promise<RouteResult>
  onReload: () => void
  apply: (route: StoredRoute) => void
  editText: TextEditClient
}) {
  const t = useTexts()
  const { trip, route: plan } = route
  const [selected, select] = useState(0)
  const dayIndex = Math.min(selected, plan.days.length - 1)
  const day = plan.days[dayIndex]
  // The place search: closed, or open with the name a text edit could not match (FR-46).
  const [adding, setAdding] = useState<{ query: string }>()
  const [busy, setBusy] = useState(false)
  const [problem, fail] = useState<Problem>()
  const [notice, say] = useState<keyof Texts['route']['notices']>()
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => say(undefined), 3200)
    return () => window.clearTimeout(timer)
  }, [notice])
  const [pendingEdit, setPendingEdit] = useState<Change['type']>()
  const { list, capture } = useRouteMotion(route.version, day.day_number)
  const { sheet, settle, handle, panel } = useSheet()
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const title = useRef<HTMLHeadingElement>(null)
  const days = t.common.days(trip.day_count)
  const dates = dateRange(trip.start_date, trip.day_count)
  const warnings = plan.warnings ?? []
  const incomplete =
    warnings.some((w) => w.code === 'BUDGET_INCOMPLETE') ||
    plan.days.some((d) => d.stops.some((s) => s.cost_try == null))
  const total = kurus(plan.total_cost_try)
  const left = kurus(trip.budget_try) - total
  const [chosen, pick] = useState<number>()
  const active =
    day.stops.find((s) => s.kind === 'visit' && s.place_id === chosen) ??
    day.stops.find((s) => s.kind === 'visit')
  const [details, show] = useState<number>()
  // An edit can take the place out of the route while its dialog is open: nothing is left to show.
  if (
    details != null &&
    !plan.days.some((d) => d.stops.some((s) => s.kind === 'visit' && s.place_id === details))
  )
    show(undefined)
  const ref = useRef(false)
  function chooseDay(index: number) {
    select(index)
    pick(undefined)
    fail(undefined)
    say(undefined)
  }
  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    const last = plan.days.length - 1
    const next = (
      {
        ArrowRight: dayIndex === last ? 0 : dayIndex + 1,
        ArrowLeft: dayIndex === 0 ? last : dayIndex - 1,
        Home: 0,
        End: last,
      } as Record<string, number>
    )[event.key]
    if (next === undefined) return
    event.preventDefault()
    chooseDay(next)
    tabs.current[next]?.focus()
  }
  async function change(edit: Change) {
    if (ref.current || busy) return
    ref.current = true
    setPendingEdit(edit.type)
    setBusy(true)
    fail(undefined)
    say(undefined)
    try {
      const r = await changeVisit(route, edit)
      if (!r.ok) {
        fail(r)
        return
      }
      capture()
      setTextVersion((v) => v + 1)
      mark(routeChanges(route, r.data).changes)
      apply(r.data)
      if (edit.type === 'add') {
        select(edit.day - 1)
        setAdding(undefined)
      }
      pick(edit.type === 'remove' ? undefined : edit.place)
      say(edit.type)
    } finally {
      setBusy(false)
      setPendingEdit(undefined)
      ref.current = false
    }
  }
  const [textVersion, setTextVersion] = useState(0)
  const [updates, mark] = useState(new Map<number, ChangeLabel>())
  /** FR-48. Show the day containing the first changed visit. */
  function applyText(next: StoredRoute) {
    const { changes, firstDay } = routeChanges(route, next)
    capture()
    mark(changes)
    select(firstDay == null ? Math.min(dayIndex, next.route.days.length - 1) : firstDay - 1)
    pick(changes.keys().next().value)
    fail(undefined)
    say(undefined)
    apply(next)
  }
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (saved) title.current?.focus()
  }, [saved])
  const date = tripDay(trip.start_date, day.day_number)
  return (
    <div className="route-layout" data-sheet={sheet} data-changing={busy}>
      <div className="route-info">
        <header className="route-header">
          <Cover detail routeId={route.id} />
          <div>
            <h1 ref={title} tabIndex={-1}>
              {route.title ?? t.common.draft}
            </h1>
            <p className="hint">{dates ? dates + ' · ' + days : days}</p>
          </div>
          {route.status === 'draft' && (
            <SaveDraft
              disabled={busy}
              save={async (t) => {
                setBusy(true)
                try {
                  const result = await save(t)
                  if (result.ok) {
                    setTextVersion((v) => v + 1)
                    setSaved(true)
                    say('saved')
                  }
                  return result
                } finally {
                  setBusy(false)
                }
              }}
              onReload={onReload}
            />
          )}
        </header>
        <section className="stats" aria-label={t.route.totals}>
          <Stat label={t.route.totalCost} value={bound(incomplete && t.route.atLeast, total)} />
          <Stat label={t.route.transport} value={formatLira(Number(route.transport_try))} />
          <Stat label={t.route.travel} value={duration(plan.total_travel_minutes)} />
          <Balance left={left} incomplete={incomplete} />
        </section>
        <Warnings warnings={warnings.filter((w) => w.day == null)} />
        <div
          data-glass-host=""
          className="day-tabs liquid-track"
          role="tablist"
          aria-label={t.route.days}
        >
          <GlassLens value={String(dayIndex)} />
          {plan.days.map((d, index) => {
            const value = tripDay(trip.start_date, d.day_number)
            return (
              <button
                key={d.day_number}
                type="button"
                ref={(e) => {
                  tabs.current[index] = e
                }}
                role="tab"
                id={'day-tab-' + d.day_number}
                aria-label={dayName(trip.start_date, d.day_number)}
                aria-selected={index === dayIndex}
                aria-controls="day-panel"
                tabIndex={index === dayIndex ? 0 : -1}
                className="chip"
                onClick={() => chooseDay(index)}
                onKeyDown={onTabKey}
              >
                {index === dayIndex && <span data-glass-highlight="" aria-hidden="true" />}
                <small>{value ? formatWeekday(value) : t.route.dayShort}</small>{' '}
                <strong>{value ? value.getDate() : d.day_number}</strong>
              </button>
            )
          })}
        </div>
      </div>
      <section
        ref={panel}
        id="day-panel"
        role="tabpanel"
        aria-labelledby={'day-tab-' + day.day_number}
      >
        <h2 className="visually-hidden">{dayName(trip.start_date, day.day_number)}</h2>
        <DayMap
          updates={updates}
          route={route}
          dayNumber={day.day_number}
          active={active}
          pick={pick}
          details={show}
          busy={busy}
        />
        <div ref={list} className="day-list">
          <div className="sheet-controls">
            <div className="sheet-handle" aria-hidden="true" {...handle} />
            <div data-glass-host="" className="liquid-track sheet-switch">
              <GlassLens value={sheet} />
              {(['map', 'both', 'list'] as const).map((s) => (
                <button
                  type="button"
                  data-glass-option=""
                  key={s}
                  aria-pressed={s === sheet}
                  onClick={() => settle(s)}
                >
                  {sheet === s && <span data-glass-highlight="" aria-hidden="true" />}
                  <span>{t.route[s]}</span>
                </button>
              ))}
            </div>
          </div>
          {sheet === 'list' && (
            <p className="hint list-credit">
              ©{' '}
              <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
                {t.common.osmContributors}
              </a>
            </p>
          )}
          <div className="day-intro">
            <strong>{date ? formatLongDay(date) : t.common.day(day.day_number)}</strong>
            <button
              className="chip-button"
              type="button"
              disabled={busy}
              onClick={() => {
                fail(undefined)
                setAdding({ query: '' })
              }}
            >
              <PlusIcon aria-hidden="true" /> {t.common.addPlace}
            </button>
          </div>
          {problem && !adding && <Refusal error={problem} reload={onReload} />}
          <DayView
            key={day.day_number}
            updates={updates}
            route={route}
            dayNumber={day.day_number}
            stops={day.stops}
            active={active?.place_id}
            select={pick}
            details={show}
            busy={busy}
            change={change}
          />
        </div>
      </section>
      {notice && (
        <p role="status" className="edit-progress edit-confirmed">
          {t.route.notices[notice]}
        </p>
      )}
      {pendingEdit && !adding && (
        <p role="status" className="edit-progress">
          {t.route.pending[pendingEdit]}
        </p>
      )}
      <TextEditor
        key={textVersion}
        route={route}
        submit={editText}
        locked={busy}
        onBusy={setBusy}
        onApply={applyText}
        onReload={onReload}
        onFindPlace={(query) => {
          fail(undefined)
          setAdding({ query })
        }}
      />
      {details != null && (
        <VisitDialog id={details} route={route} close={() => show(undefined)} reload={onReload} />
      )}
      {adding && (
        <AddVisit
          day={day.day_number}
          route={route}
          reload={onReload}
          busy={busy}
          problem={problem}
          query={adding.query}
          onSearch={() => fail(undefined)}
          close={() => {
            setAdding(undefined)
            fail(undefined)
          }}
          add={(place, day) => void change({ type: 'add', place, day })}
        />
      )}
    </div>
  )
}

function Balance({
  left,
  incomplete,
  daily = false,
}: {
  left: number
  incomplete: boolean
  daily?: boolean
}) {
  const t = useTexts().route
  const over = left < 0
  const label = over
    ? daily
      ? t.overBudgetAfterDay
      : t.overBudget
    : daily
      ? t.budgetLeftAfterDay
      : t.budgetLeft
  return (
    <Stat
      label={label}
      value={bound(incomplete && (over ? t.atLeast : t.atMost), Math.abs(left))}
    />
  )
}

/** FR-56. Pins and rows share place IDs, even after rearranging the day's meals. */
function DayMap({
  updates,
  route,
  dayNumber,
  active,
  pick,
  details,
  busy,
}: {
  busy: boolean
  route: StoredRoute
  dayNumber: number
  updates: ReadonlyMap<number, ChangeLabel>
  active?: RouteStop
  pick: (id: number) => void
  details: (id: number) => void
}) {
  const t = useTexts()
  const language = useLanguage()
  // The names on the pins follow the language.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const points = useMemo(() => dayPoints(route, dayNumber), [route, dayNumber, language])
  const index = points.visits.findIndex((v) => v.id === active?.place_id)
  const visit = points.visits[index]
  return (
    <RouteMap
      key={dayNumber}
      points={points}
      updates={updates}
      label={t.route.mapOfDay(dayNumber)}
      selected={index}
      onSelect={pick}
    >
      {visit && active && (
        <button
          type="button"
          data-glass-host=""
          className="floating-stop"
          disabled={busy}
          onClick={() => details(visit.id)}
        >
          <GlassLayer material="clear" tint={0.94} blur={10} pull={false} />
          <b key={visit.id}>{visit.number}</b>
          <span>
            <strong>{visit.name}</strong>
            <small>
              {clock(active.arrival_minute)}–{clock(active.departure_minute)} ·{' '}
              {cost(active.cost_try ?? null)}
            </small>
          </span>
          <CaretRightIcon aria-hidden="true" />
        </button>
      )}
    </RouteMap>
  )
}
/** "Day 2 · Sun 27 Dec". */
function dayName(startDate: string, dayNumber: number): string {
  const date = tripDay(startDate, dayNumber)
  const day = texts().common.day(dayNumber)
  // The weekday first in both languages, as the tabs show it: speech control needs the name of a
  // tab to contain its visible text (WCAG 2.5.3).
  return date ? `${day} · ${formatWeekday(date)} ${formatDayMonth(date)}` : day
}

function DayView({
  route,
  dayNumber,
  stops,
  active,
  select,
  details,
  busy,
  change,
  updates,
}: {
  updates: ReadonlyMap<number, ChangeLabel>
  active?: number | null
  select: (id: number) => void
  details: (id: number) => void
  busy: boolean
  change: (edit: Change) => void
  route: StoredRoute
  dayNumber: number
  stops: RouteStop[]
}) {
  const t = useTexts()
  const { trip, places, route: plan } = route
  const warningsOf = (position: number | null) =>
    (plan.warnings ?? []).filter((w) => w.day === dayNumber && (w.position ?? null) === position)
  const unknownCost = stops.some((stop) => stop.cost_try == null)
  const daily = route.day_totals[dayNumber - 1]
  const known = kurus(daily.cost_try) - kurus(daily.transport_try)
  const left = route.day_totals
    .slice(0, dayNumber)
    .reduce((balance, d) => balance - kurus(d.cost_try), kurus(trip.budget_try))
  const uncertain = plan.days
    .slice(0, dayNumber)
    .some((d) => d.stops.some((s) => s.cost_try == null))
  const count = stops.filter((s) => s.kind === 'visit').length
  const travel = stops.reduce((sum, stop) => sum + (stop.travel_minutes_from_previous ?? 0), 0)
  // The day starts at the accommodation; a meal there has no leg, so the first leg leaves from it.
  const firstLeg = stops.findIndex((stop) => stop.kind === 'visit')
  let visitNumber = 0

  return (
    <div className="timeline" aria-busy={busy}>
      <section className="stats stats-day" aria-label={t.route.dayTotals(dayNumber)}>
        {kurus(daily.transport_try) > 0 && (
          <Stat label={t.route.feesAndMeals} value={bound(unknownCost && t.route.atLeast, known)} />
        )}
        <Stat label={t.route.transport} value={formatLira(Number(daily.transport_try))} />
        <Stat
          label={t.route.dayTotal}
          value={bound(unknownCost && t.route.atLeast, kurus(daily.cost_try))}
        />
        <Stat label={t.route.travel} value={duration(travel)} />
        <Balance left={left} incomplete={uncertain} daily />
      </section>
      <Warnings warnings={warningsOf(null)} />

      <ol className="stop-list">
        {stops.map((stop, index) => {
          const place = stop.place_id == null ? undefined : places[String(stop.place_id)]
          const name =
            stop.kind === 'meal'
              ? (t.route.meals[stop.label ?? ''] ?? stop.label ?? t.route.meal)
              : place
                ? placeName(place)
                : t.route.place
          const number = stop.kind === 'visit' ? ++visitNumber : null
          const stopWarnings = warningsOf(stop.position)
          const estimated = stopWarnings.some((w) => w.code === 'TRAVEL_ESTIMATED')
          const times = `${clock(stop.arrival_minute)}–${clock(stop.departure_minute)}`
          const id = stop.place_id
          const photo = place && (placePhoto(name) ?? placePhoto(place.name))
          const category = place && t.route.categories[place.category_code]
          return (
            <li
              key={id ?? 'meal-' + stop.position}
              className="stop"
              data-visit={id ?? undefined}
              data-active={id != null && active === id}
              aria-label={name}
            >
              <span className={number ? 'stop-number' : 'stop-number meal'} aria-hidden={!number}>
                {number ?? <ForkKnifeIcon size={14} weight="bold" />}
              </span>
              <div className="stop-body">
                {stop.travel_minutes_from_previous != null && stop.travel_mode && (
                  <p className="stop-leg">
                    {leg(stop, index === firstLeg && !!trip.accommodation, estimated)}
                  </p>
                )}
                {id != null && updates.has(id) && (
                  <span key={route.version} className="updated">
                    {t.route.updated}
                    <span>{updates.get(id)?.()}</span>
                  </span>
                )}
                <div className="stop-title">
                  <h3>
                    {id != null && place ? (
                      <button
                        className="stop-name"
                        aria-pressed={active === id}
                        onClick={() => select(id)}
                        type="button"
                      >
                        {photo ? (
                          <img src={photo} alt="" loading="lazy" />
                        ) : (
                          <InterestIcon interest={place.category_code} />
                        )}
                        {name}
                      </button>
                    ) : (
                      name
                    )}
                  </h3>
                  <span className="stop-cost">{cost(stop.cost_try ?? null)}</span>
                </div>
                <p className="hint">{category ? `${category} · ${times}` : times}</p>
                {stop.suggestion && (
                  <p className="hint meal-dish">
                    {/* A dish has a Turkish and an English name, like a place. */}
                    {t.route.dish(placeName(stop.suggestion))}
                  </p>
                )}
                {id != null && number != null && (
                  <div className="stop-actions">
                    <button
                      type="button"
                      disabled={busy}
                      className="inline-link"
                      aria-label={t.route.detailsFor(name)}
                      onClick={() => {
                        select(id)
                        details(id)
                      }}
                    >
                      {t.route.details}
                    </button>
                    <button
                      type="button"
                      className="round"
                      disabled={busy || number === 1}
                      aria-label={t.route.moveUp(name)}
                      onClick={() => change({ type: 'move', direction: 'up', place: id })}
                    >
                      <ArrowUpIcon />
                    </button>
                    <button
                      type="button"
                      className="round"
                      disabled={busy || number === count}
                      aria-label={t.route.moveDown(name)}
                      onClick={() => change({ type: 'move', direction: 'down', place: id })}
                    >
                      <ArrowDownIcon />
                    </button>
                    <button
                      type="button"
                      className="round remove"
                      disabled={busy || count === 1}
                      aria-label={t.route.remove(name)}
                      onClick={() => change({ type: 'remove', place: id })}
                    >
                      <TrashIcon />
                    </button>
                  </div>
                )}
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
  )
}

/** A refusal of the save that is not about the title: a reload shows the route as it is now. */
interface SaveProblem {
  message: string
  reload: boolean
}

function SaveDraft({
  disabled,
  save,
  onReload,
}: {
  disabled: boolean
  save: (title: string) => Promise<RouteResult>
  onReload: () => void
}) {
  const t = useTexts()
  const trigger = useRef<HTMLButtonElement>(null)
  const returning = useRef(false)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open && returning.current) {
      trigger.current?.focus()
      returning.current = false
    }
  }, [open])
  const [title, setTitle] = useState('')
  const [titleError, setTitleError] = useState<string>()
  const [problem, setProblem] = useState<SaveProblem>()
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
      <button
        type="button"
        ref={trigger}
        disabled={disabled}
        className="chip-button chip-primary"
        onClick={() => setOpen(true)}
      >
        {t.common.save}
      </button>
    )
  }
  return (
    <form className="route-rename save-draft" onSubmit={submit} noValidate>
      <label htmlFor="draft-title" className="visually-hidden">
        {t.common.title}
      </label>
      <input
        id="draft-title"
        className="input"
        value={title}
        maxLength={200}
        placeholder={t.route.titleExample}
        autoFocus
        aria-invalid={!!titleError}
        aria-describedby={titleError ? 'draft-title-error' : undefined}
        onChange={(e) => setTitle(e.target.value)}
      />
      {titleError && (
        <p id="draft-title-error" className="field-error">
          {messageText(titleError)}
        </p>
      )}
      {problem && (
        <div role="alert" className="form-error routes-problem">
          <span>{messageText(problem.message)}</span>
          {problem.reload && (
            <button type="button" className="inline-link" onClick={onReload}>
              {t.common.reload}
            </button>
          )}
        </div>
      )}
      <div className="route-actions">
        <button
          type="submit"
          className="chip-button chip-primary"
          disabled={disabled || busy || title.trim() === ''}
        >
          {t.route.saveRoute}
        </button>
        <button
          type="button"
          className="chip-button"
          disabled={busy}
          onClick={() => {
            returning.current = true
            setOpen(false)
          }}
        >
          {t.common.cancel}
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
function bound(qualifier: ((amount: string) => string) | false, amountInKurus: number): string {
  const text = formatLira(amountInKurus / 100)
  return qualifier ? qualifier(text) : text
}

/** "46 min", "1 h 16 min". */
function duration(minutes: number): string {
  const t = texts().common
  if (minutes < 60) return t.minutes(minutes)
  const rest = minutes % 60
  const hours = t.hours(Math.floor(minutes / 60))
  return rest ? `${hours} ${t.minutes(rest)}` : hours
}

/** "Walk 8 min", "From your accommodation · drive 25 min · estimated". */
function leg(stop: RouteStop, fromAccommodation: boolean, estimated: boolean): string {
  const t = texts().route
  const time = duration(stop.travel_minutes_from_previous ?? 0)
  const move = stop.travel_mode === 'driving' ? t.drive(time) : t.walk(time)
  const text = fromAccommodation ? t.fromStay(move) : move
  return estimated ? t.estimated(text) : text
}
