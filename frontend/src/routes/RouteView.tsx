import { GlassLens, GlassLayer } from '@/components/ui/glass'
import { useCoverFlight } from '@/motion/coverFlight'
import { useRouteMotion } from '@/motion/useRouteMotion'
import { routeChanges, type ChangeLabel } from './routeChanges'
import { useSheet } from './useSheet'
import {
  ArrowLeftIcon,
  ForkKnifeIcon,
  HouseIcon,
  WarningIcon,
  ArrowUpIcon,
  ArrowDownIcon,
  TrashIcon,
  PlusIcon,
  CaretRightIcon,
  BoatIcon,
  CarIcon,
  ClockIcon,
  CompassIcon,
  GaugeIcon,
  ProhibitIcon,
  SparkleIcon,
  TrainIcon,
  UserIcon,
  WalletIcon,
  PersonSimpleWalkIcon,
  InfoIcon,
  ArrowSquareOutIcon,
} from '@phosphor-icons/react'
import { editByText, undoTextEdit } from '@/api/textEdits'
import { getPaths, type DayPaths, type PathsLoader } from '@/api/paths'
import { getExplanations, type ExplanationsLoader } from '@/api/explanations'
import { getTransit, type RouteTransit, type TransitLoader } from '@/api/transit'
import { changeVisit, type Change, type Problem } from '@/api/visits'
import { placePhoto, routeCoverPhoto } from '@/assets/placePhoto'
import { Cover } from '@/components/layout/Destination'
import { usePageTitle } from '@/components/layout/usePageTitle'
import { RouteSkeleton } from '@/components/ui/Skeleton'
import { PlaceThumb } from './PlaceThumb'
import { TextEditor, type TextEditClient } from './TextEditor'
import { VisitDialog, AddVisit, Refusal } from './VisitDialogs'
import { VisitedButton } from './VisitedButton'
import { clock, kurus } from './visitFormat'
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { RouteResult, RouteStop, RouteWarning, StoredRoute } from '@/api/savedRoutes'
import {
  messageText,
  placeName,
  texts,
  useLanguage,
  useTexts,
  type Language,
  type Texts,
} from '@/i18n'
import {
  dateRange,
  formatDayMonth,
  formatLira,
  formatLongDay,
  formatWeekday,
  tripDay,
} from '@/trip/summary'

import { CardCharge, CardLine } from './CardLine'
import { routeCosts, stopCost, stopPayment } from './cardPricing'
import { dayPoints } from './mapPoints'
import { RouteMap, type MapLeg } from './RouteMap'
import {
  badgeName,
  legNotice,
  legPaths,
  lineColors,
  mapsUrl,
  suggestionParts,
  suggestionText,
} from './transitFormat'
import { warningText } from './warnings'

interface RouteViewProps {
  load: () => Promise<RouteResult>
  /** Saves a draft under a title; the answer is the saved route. */
  save: (route: StoredRoute, title: string) => Promise<RouteResult>
  /** Edits the route with a sentence; tests replace it. */
  editText?: TextEditClient
  /** Asks for the public transport suggestions after the route is shown; tests replace it. */
  loadTransit?: TransitLoader
  /** Asks for the shown day's ways along the streets; tests replace it. */
  loadPaths?: PathsLoader
  /** Asks for the explanations in the page's language; tests replace it. */
  loadExplanations?: ExplanationsLoader
  onBack: () => void
}

/** The suggestions of the route on the page; `off` when the source gave none (FR-69). */
type TransitState =
  | { status: 'loading' }
  | { status: 'off' }
  | { status: 'ready'; data: RouteTransit }

/** The suggestions to show. */
const shownTransit = (state: TransitState) => (state.status === 'ready' ? state.data : undefined)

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
 * FR-60 and UC-04. After the route is shown, each leg between two visits gets a public transport
 * suggestion or a short notice; the route never waits for them and does not change (FR-69).
 */
export function RouteView({
  load,
  save,
  onBack,
  editText = editByText,
  loadTransit = getTransit,
  loadPaths = getPaths,
  loadExplanations = getExplanations,
}: RouteViewProps) {
  const t = useTexts()
  const takeOff = useCoverFlight()
  const [view, setView] = useState<ViewState>({ status: 'loading' })
  const [generation, setGeneration] = useState(0)
  const [selected, select] = useState(0)

  useEffect(() => {
    let current = true
    load().then((result) => {
      if (!current) return
      if (result.ok) {
        select(0)
        setView({ status: 'ready', route: result.route })
      } else if (!result.loginNeeded) {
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

  const backButton = (
    <button
      type="button"
      className="inline-link back-link"
      onClick={(e) => {
        if (view.status === 'ready')
          takeOff(
            e.currentTarget.closest('.route-page')?.querySelector<HTMLImageElement>(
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
  )

  usePageTitle(
    view.status === 'ready' ? (view.route.title ?? t.common.draft) : t.common.myRoutes,
  )

  const activeDayNumber =
    view.status === 'ready'
      ? view.route.route.days[Math.min(selected, view.route.route.days.length - 1)].day_number
      : 1

  return (
    <main className="page route-page">
      <div className="route-top">
        {backButton}
        {view.status === 'ready' && (
          <TripPrefs route={view.route} dayNumber={activeDayNumber} />
        )}
      </div>

      {view.status === 'loading' && (
        <>
          <p role="status" className="hint">
            {t.common.loadingRoute}
          </p>
          <RouteSkeleton />
        </>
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
          selected={selected}
          select={select}
          apply={(route) => setView({ status: 'ready', route })}
          editText={editText}
          loadTransit={loadTransit}
          loadPaths={loadPaths}
          loadExplanations={loadExplanations}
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
  selected,
  select,
  route,
  save,
  onReload,
  apply,
  editText,
  loadTransit,
  loadPaths,
  loadExplanations,
}: {
  selected: number
  select: (index: number) => void
  route: StoredRoute
  save: (title: string) => Promise<RouteResult>
  onReload: () => void
  apply: (route: StoredRoute) => void
  editText: TextEditClient
  loadTransit: TransitLoader
  loadPaths: PathsLoader
  loadExplanations: ExplanationsLoader
}) {
  const t = useTexts()
  const { trip, route: plan } = route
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
  const { total, transport, unknown: incomplete } = routeCosts(route)
  const left = kurus(trip.budget_try) - total
  const [chosen, pick] = useState<number>()
  // Counts the traveler's choices, so choosing the chosen visit again frames its leg again.
  const [focus, refocus] = useState(0)
  const choose = useCallback((id: number) => {
    pick(id)
    refocus((n) => n + 1)
  }, [])
  const active =
    chosen != null && chosen < 0
      ? undefined
      : (day.stops.find((s) => s.kind === 'visit' && s.place_id === chosen) ??
        day.stops.find((s) => s.kind === 'visit'))
  const selectedLeg = chosen != null && chosen < 0 ? chosen : (active?.place_id ?? undefined)
  const [details, show] = useState<number>()
  // An edit can take the place out of the route while its dialog is open: nothing is left to show.
  if (
    details != null &&
    !plan.days.some((d) => d.stops.some((s) => s.kind === 'visit' && s.place_id === details))
  )
    show(undefined)
  // Apart from the route: a mark is no new version of it, so the map and the ways stay as they are.
  const [visited, setVisited] = useState<ReadonlySet<number>>(
    () => new Set(route.visited_place_ids),
  )
  const markAs = useCallback((id: number, marked: boolean) => {
    setVisited((current) => {
      const next = new Set(current)
      if (marked) next.add(id)
      else next.delete(id)
      return next
    })
  }, [])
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
  /** FR-48. Show the day containing the first changed visit (or accommodation stop, CR-16). */
  function applyText(next: StoredRoute) {
    const { changes, firstDay, firstLeg } = routeChanges(route, next)
    capture()
    mark(changes)
    select(firstDay == null ? Math.min(dayIndex, next.route.days.length - 1) : firstDay - 1)
    const nextChosen = changes.keys().next().value ?? firstLeg
    pick(nextChosen)
    if (firstLeg != null) refocus((n) => n + 1)
    fail(undefined)
    say(undefined)
    apply(next)
  }
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (saved) title.current?.focus()
  }, [saved])
  const transit = useTransit(route, loadTransit)
  const paths = usePaths(route, day.day_number, loadPaths)
  const explain = useExplanations(route, loadExplanations)
  const date = tripDay(trip.start_date, day.day_number)
  const coverNames: string[] = []
  for (const routeDay of plan.days) {
    for (const stop of routeDay.stops) {
      if (stop.place_id == null) continue
      const place = route.places[String(stop.place_id)]
      if (!place) continue
      if (place.name) coverNames.push(place.name)
      if (place.name_en && place.name_en !== place.name) coverNames.push(place.name_en)
    }
  }
  const coverPhoto = routeCoverPhoto(coverNames)
  return (
    <div className="route-layout" data-sheet={sheet} data-changing={busy}>
      <div className="route-info">
        <header className="route-header">
          <Cover detail routeId={route.id} photo={coverPhoto} />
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
          <Stat label={t.route.transport} value={formatLira(transport / 100)} />
          <Stat label={t.route.travel} value={duration(plan.total_travel_minutes)} />
          <Balance left={left} incomplete={incomplete} />
        </section>
        <CardLine route={route} />
        <Warnings warnings={warnings.filter((w) => w.day == null)} places={route.places} />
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
          visited={visited}
          route={route}
          dayNumber={day.day_number}
          active={active}
          selectedLeg={selectedLeg}
          pick={choose}
          focus={focus}
          details={show}
          busy={busy}
          transit={shownTransit(transit)}
          paths={paths}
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
          <TransitStatus state={transit} dayNumber={day.day_number} />
          {problem && !adding && <Refusal error={problem} reload={onReload} />}
          <DayView
            key={day.day_number}
            updates={updates}
            route={route}
            dayNumber={day.day_number}
            stops={day.stops}
            active={selectedLeg}
            select={choose}
            details={show}
            busy={busy}
            change={change}
            visited={visited}
            markAs={markAs}
            reload={onReload}
            transit={shownTransit(transit)}
            explain={explain}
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
        externalEdit={textVersion}
        route={route}
        submit={editText}
        undo={undoTextEdit}
        activeDay={day.day_number}
        locked={busy}
        onBusy={setBusy}
        onApply={applyText}
        onReload={onReload}
        onAddPlace={(place) => void change({ type: 'add', place: place.place_id, day: day.day_number })}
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

/** Active route preferences strip: above the map on desktop, below the back link on mobile (CR-16). */
function TripPrefs({ route, dayNumber }: { route: StoredRoute; dayNumber: number }) {
  const t = useTexts()
  const strip = useScrollableStrip()
  const { trip, preferences } = route
  const dayKey = String(dayNumber)
  const transitModes = preferences?.transit_modes ?? []
  const isTransit = trip.transport_mode === 'transit' || transitModes.length > 0
  const transportLabel =
    transitModes.length > 0
      ? transitModes.map((m) => t.route.prefTransitMode[m] ?? m).join(', ')
      : isTransit
        ? t.form.transportModes.transit
        : t.form.transportModes.driving

  const dayHoursOv = preferences?.day_hours_overrides?.[dayKey]
  const startMin = dayHoursOv?.start_minute ?? preferences?.day_start_minute ?? 9 * 60
  const endMin = dayHoursOv?.end_minute ?? preferences?.day_end_minute ?? 22 * 60
  const customHours = startMin !== 9 * 60 || endMin !== 22 * 60

  const mealOv = preferences?.meal_times_overrides?.[dayKey]
  const lunchMin = mealOv?.lunch_minute ?? preferences?.lunch_minute ?? null
  const dinnerMin = mealOv?.dinner_minute ?? preferences?.dinner_minute ?? null
  const mealLen = mealOv?.meal_minutes ?? preferences?.meal_minutes ?? null
  const mealParts: string[] = []
  if (lunchMin != null) mealParts.push(t.route.prefLunch(clock(lunchMin)))
  if (dinnerMin != null) mealParts.push(t.route.prefDinner(clock(dinnerMin)))
  if (mealLen != null && mealLen !== 60) mealParts.push(t.route.prefMealLen(mealLen))

  const maxWalk = preferences?.max_walking_minutes ?? null
  const categoryWeights = preferences?.category_weights ?? {}
  const activeInterests = trip.interests.filter((c) => categoryWeights[c] !== 0)
  const interestNames = activeInterests.map((c) => t.categories[c])
  const interestSummary =
    interestNames.length > 2
      ? `${interestNames.slice(0, 2).join(', ')} +${interestNames.length - 2}`
      : interestNames.join(', ')
  const preferredCats = Object.entries(categoryWeights)
    .filter(([, w]) => w === 2)
    .map(([c]) => c as keyof typeof t.categories)
  const excludedCats = Object.entries(categoryWeights)
    .filter(([, w]) => w === 0)
    .map(([c]) => c as keyof typeof t.categories)

  const stayName = trip.accommodation?.name || t.route.prefStay

  return (
    <ul ref={strip} className="trip-prefs" aria-label={t.route.preferences}>
      <li data-custom={isTransit || undefined}>
        {isTransit ? (
          <TrainIcon size={14} aria-hidden="true" />
        ) : (
          <CarIcon size={14} aria-hidden="true" />
        )}
        <span>{transportLabel}</span>
      </li>
      <li data-custom={customHours || undefined}>
        <ClockIcon size={14} aria-hidden="true" />
        <span>
          {clock(startMin)}–{clock(endMin)}
        </span>
      </li>
      <li>
        <GaugeIcon size={14} aria-hidden="true" />
        <span>{t.form.paces[trip.pace]}</span>
      </li>
      <li>
        <WalletIcon size={14} aria-hidden="true" />
        <span>{t.form.budgetLevels[trip.budget_level]}</span>
      </li>
      <li>
        <UserIcon size={14} aria-hidden="true" />
        <span>{t.form.visitorTypes[trip.visitor_type]}</span>
      </li>
      {trip.accommodation && (
        <li>
          <HouseIcon size={14} aria-hidden="true" />
          <span title={stayName}>{stayName}</span>
        </li>
      )}
      {interestSummary && (
        <li title={interestNames.join(', ')}>
          <CompassIcon size={14} aria-hidden="true" />
          <span>{interestSummary}</span>
        </li>
      )}
      {preferredCats.map((cat) => (
        <li key={`more-${cat}`} data-custom="true">
          <SparkleIcon size={14} aria-hidden="true" />
          <span>{t.route.prefMore(t.categories[cat])}</span>
        </li>
      ))}
      {excludedCats.map((cat) => (
        <li key={`no-${cat}`} data-custom="true">
          <ProhibitIcon size={14} aria-hidden="true" />
          <span>{t.route.prefNo(t.categories[cat])}</span>
        </li>
      ))}
      {maxWalk != null && maxWalk < 20 && (
        <li data-custom="true">
          <PersonSimpleWalkIcon size={14} aria-hidden="true" />
          <span>{t.route.prefWalk(maxWalk)}</span>
        </li>
      )}
      {mealParts.length > 0 && (
        <li data-custom="true">
          <ForkKnifeIcon size={14} aria-hidden="true" />
          <span>{mealParts.join(' · ')}</span>
        </li>
      )}
    </ul>
  )
}

/**
 * On a phone the preferences are one row that scrolls sideways (routes.css), so the route starts
 * higher on the screen. While part of the row is outside, the keyboard can reach and scroll it, and
 * its end fades out (NFR-19, NFR-20).
 */
function useScrollableStrip() {
  const strip = useRef<HTMLUListElement>(null)
  useEffect(() => {
    const node = strip.current
    if (!node || typeof ResizeObserver === 'undefined') return
    const measure = () => {
      const rest = node.scrollWidth - node.clientWidth
      if (rest > 1) node.tabIndex = 0
      else node.removeAttribute('tabindex')
      node.toggleAttribute('data-more', rest - node.scrollLeft > 1)
    }
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    for (const chip of node.children) observer.observe(chip)
    node.addEventListener('scroll', measure, { passive: true })
    return () => {
      observer.disconnect()
      node.removeEventListener('scroll', measure)
    }
  })
  return strip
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
      over={over}
      value={bound(incomplete && (over ? t.atLeast : t.atMost), Math.abs(left))}
    />
  )
}

/** FR-56. Pins and rows share place IDs, even after rearranging the day's meals. */
function DayMap({
  updates,
  visited,
  route,
  dayNumber,
  active,
  selectedLeg,
  pick,
  details,
  busy,
  transit,
  paths,
  focus,
}: {
  busy: boolean
  route: StoredRoute
  dayNumber: number
  updates: ReadonlyMap<number, ChangeLabel>
  visited: ReadonlySet<number>
  active?: RouteStop
  selectedLeg?: number
  pick: (id: number) => void
  details: (id: number) => void
  transit?: RouteTransit
  paths?: DayPaths
  focus: number
}) {
  const t = useTexts()
  const language = useLanguage()
  // The names on the pins follow the language.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const points = useMemo(() => dayPoints(route, dayNumber), [route, dayNumber, language])
  // Every leg in its own style, with its suggestion as soon as it has one (FR-69).
  // The windows' texts follow the language, like the pins' names.
  const legs = useMemo(
    () => mapLegs(route, dayNumber, transit, paths),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [route, dayNumber, transit, paths, language],
  )
  const index = points.visits.findIndex((v) => v.id === active?.place_id)
  // Stable, so the map does not draw its pins again on every render.
  const pickPin = useCallback(
    (id: number) => {
      pick(id)
      reveal(`.stop[data-visit="${id}"]`)
    },
    [pick],
  )
  const pickLeg = useCallback(
    (id: number) => {
      pick(id)
      reveal(`.stop-connector[data-leg-to="${id}"]`)
    },
    [pick],
  )
  const visit = points.visits[index]
  return (
    <RouteMap
      key={dayNumber}
      points={points}
      updates={updates}
      visited={visited}
      label={t.route.mapOfDay(dayNumber)}
      selected={index}
      selectedLeg={selectedLeg}
      onSelect={pickPin}
      legs={legs}
      onPickLeg={pickLeg}
      focus={focus}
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
              {stopCost(route, active)}
            </small>
          </span>
          <CaretRightIcon aria-hidden="true" />
        </button>
      )}
    </RouteMap>
  )
}
/**
 * Scrolls the list to an element chosen on the map, only where the list is beside the map
 * (routes.css, 961px and wider): on a phone the list is below it, and the traveler stays on the map.
 */
function reveal(selector: string) {
  if (window.matchMedia && !window.matchMedia('(min-width: 961px)').matches) return
  document.querySelector(selector)?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
}

/** The day's legs for the map: from the accommodation or the last visit to each visit. */
function mapLegs(
  route: StoredRoute,
  dayNumber: number,
  transit?: RouteTransit,
  ways?: DayPaths,
): MapLeg[] {
  const day = route.route.days.find((d) => d.day_number === dayNumber)
  const stay = route.trip.accommodation
  const isTransitRoute = route.trip.transport_mode === 'transit'
  // The map's label says what the list says: a ferry, public transport or a ride (CR-16).
  const ferry = (stop: RouteStop, a: [number, number], b: [number, number]) =>
    stop.travel_mode === 'driving' && isFerryCrossing(a, b)
  const way = (stop: RouteStop) =>
    ways?.legs.find((l) => l.to_position === stop.position)?.path as [number, number][] | undefined
  let from: [number, number] | undefined = stay ? [stay.lat, stay.lon] : undefined
  const legs: MapLeg[] = []
  for (const stop of day?.stops ?? []) {
    if (stop.kind === 'accommodation' && stay) {
      const to: [number, number] = [stay.lat, stay.lon]
      if (from && stop.travel_mode) {
        const paths = legPaths(transit, dayNumber, stop.position)
        const found = transit?.legs.find(
          (l) => l.day_number === dayNumber && l.to_position === stop.position,
        )
        const suggestion = found?.suggestion
        const estimated = (route.route.warnings ?? []).some(
          (w) => w.code === 'TRAVEL_ESTIMATED' && w.day === dayNumber && w.position === stop.position,
        )
        legs.push({
          visit: -stop.position,
          label: suggestion
            ? suggestionText(suggestion)
            : leg(stop, false, estimated, ferry(stop, from, to), isTransitRoute),
          mode: stop.travel_mode,
          from,
          to,
          transit: paths,
          path: way(stop),
          suggestion: suggestion ?? undefined,
          otherDate: !!suggestion && !!found?.estimated,
        })
      }
      from = to
      continue
    }
    const place = stop.place_id == null ? undefined : route.places[String(stop.place_id)]
    if (stop.kind !== 'visit' || stop.place_id == null || !place) continue
    const to: [number, number] = [place.lat, place.lon]
    if (from && stop.travel_mode) {
      const paths = legPaths(transit, dayNumber, stop.position)
      const found = transit?.legs.find(
        (l) => l.day_number === dayNumber && l.to_position === stop.position,
      )
      const suggestion = found?.suggestion
      // Marked as in the list when the route's own travel time is a straight-line estimate.
      const estimated = (route.route.warnings ?? []).some(
        (w) => w.code === 'TRAVEL_ESTIMATED' && w.day === dayNumber && w.position === stop.position,
      )
      legs.push({
        visit: stop.place_id,
        label: suggestion
          ? suggestionText(suggestion)
          : leg(
              stop,
              legs.length === 0 && !!stay,
              estimated,
              ferry(stop, from, to),
              isTransitRoute,
            ),
        mode: stop.travel_mode,
        from,
        to,
        transit: paths,
        path: way(stop),
        suggestion: suggestion ?? undefined,
        otherDate: !!suggestion && !!found?.estimated,
      })
    }
    from = to
  }
  return legs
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
  transit,
  visited,
  markAs,
  reload,
  explain,
}: {
  explain: (original: string) => Shown
  visited: ReadonlySet<number>
  markAs: (id: number, visited: boolean) => void
  reload: () => void
  transit?: RouteTransit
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
  const soFar = routeCosts(route).days.slice(0, dayNumber)
  const daily = soFar[dayNumber - 1]
  const unknownCost = daily.unknown
  const known = daily.total - daily.transport
  const left = soFar.reduce((balance, d) => balance - d.total, kurus(trip.budget_try))
  const uncertain = soFar.some((d) => d.unknown)
  const count = stops.filter((s) => s.kind === 'visit').length
  const travel = stops.reduce((sum, stop) => sum + (stop.travel_minutes_from_previous ?? 0), 0)
  // The day starts at the accommodation; a meal there has no leg, so the first leg leaves from it.
  const firstLeg = stops.findIndex((stop) => stop.kind === 'visit')
  // Each visit's leg with its two ends, for the Google Maps link of a suggestion.
  const legTo = new Map(mapLegs(route, dayNumber, transit).map((l) => [l.visit, l]))
  let visitNumber = 0

  return (
    <div className="timeline" aria-busy={busy}>
      <section className="stats stats-day" aria-label={t.route.dayTotals(dayNumber)}>
        {daily.transport > 0 && (
          <Stat label={t.route.feesAndMeals} value={bound(unknownCost && t.route.atLeast, known)} />
        )}
        <Stat label={t.route.transport} value={formatLira(daily.transport / 100)} />
        <Stat
          label={t.route.dayTotal}
          value={bound(unknownCost && t.route.atLeast, daily.total)}
        />
        <Stat label={t.route.travel} value={duration(travel)} />
        <Balance left={left} incomplete={uncertain} daily />
      </section>
      <CardCharge route={route} dayNumber={dayNumber} />
      <Warnings warnings={warningsOf(null)} places={places} />

      <ol className="stop-list">
        {stops.map((stop, index) => {
          const place = stop.place_id == null ? undefined : places[String(stop.place_id)]
          const stayTitle = trip.accommodation?.name || t.route.accommodation
          const accSubtitle =
            stop.kind === 'accommodation'
              ? (t.route.accommodationStops[stop.label ?? ''] ??
                stop.label ??
                t.route.accommodation)
              : null
          const name =
            stop.kind === 'meal'
              ? (t.route.meals[stop.label ?? ''] ?? stop.label ?? t.route.meal)
              : stop.kind === 'accommodation'
                ? stayTitle
                : place
                  ? placeName(place)
                  : t.route.place
          const number = stop.kind === 'visit' ? ++visitNumber : null
          const payment = stopPayment(route, stop.place_id)
          const stopWarnings = warningsOf(stop.position)
          const estimated = stopWarnings.some((w) => w.code === 'TRAVEL_ESTIMATED')
          const times =
            stop.arrival_minute === stop.departure_minute
              ? clock(stop.arrival_minute)
              : `${clock(stop.arrival_minute)}–${clock(stop.departure_minute)}`
          const id = stop.place_id
          const legKey = id ?? (stop.kind === 'accommodation' ? -stop.position : null)
          const mapLeg = legKey == null ? undefined : legTo.get(legKey)
          const isTransitRoute = trip.transport_mode === 'transit'
          const ferryCrossing =
            stop.travel_mode === 'driving' &&
            mapLeg != null &&
            isFerryCrossing(mapLeg.from, mapLeg.to)
          const fromAccommodation = index === firstLeg && !!trip.accommodation
          const hasTransitSuggestion =
            isTransitRoute &&
            stop.travel_mode === 'driving' &&
            !ferryCrossing &&
            !!mapLeg?.suggestion
          const photo = place && (placePhoto(name) ?? placePhoto(place.name))
          const category =
            stop.kind === 'accommodation'
              ? accSubtitle
              : place && t.route.categories[place.category_code]
          return (
            <Fragment key={id ?? `${stop.kind}-${stop.position}`}>
              {stop.travel_minutes_from_previous != null && stop.travel_mode && (
                // The leg sits between the two cards it joins, as on a transit map (FR-54, FR-69).
                // A list item of its own: an <ol> may hold only list items (axe "list").
                <li
                  className="stop-connector"
                  aria-label={t.route.wayTo(name)}
                  data-leg-to={legKey ?? undefined}
                  data-active={legKey != null && active === legKey}
                >
                  {/* Choosing the leg frames it on the map, as a click on its path does. */}
                  <button
                    type="button"
                    className="connector-choose"
                    disabled={legKey == null}
                    aria-pressed={legKey != null && active === legKey}
                    onClick={() => legKey != null && select(legKey)}
                  >
                    {ferryCrossing ? (
                      <BoatIcon size={16} aria-hidden="true" />
                    ) : stop.travel_mode === 'driving' && isTransitRoute ? (
                      <TrainIcon size={16} aria-hidden="true" />
                    ) : stop.travel_mode === 'driving' ? (
                      <CarIcon size={16} aria-hidden="true" />
                    ) : (
                      <PersonSimpleWalkIcon size={16} aria-hidden="true" />
                    )}
                    <span className="connector-text">
                      {(!hasTransitSuggestion || fromAccommodation) && (
                        <span className="stop-leg">
                          {hasTransitSuggestion
                            ? t.route.fromStayShort
                            : leg(
                                stop,
                                fromAccommodation,
                                estimated,
                                ferryCrossing,
                                isTransitRoute,
                              )}
                        </span>
                      )}
                      <LegTransit
                        transit={transit}
                        dayNumber={dayNumber}
                        position={stop.position}
                      />
                    </span>
                  </button>
                  {legKey != null && legTo.get(legKey)?.suggestion && (
                    // Step-by-step directions, live times and transfers on the day (FR-69).
                    <a
                      className="connector-maps"
                      href={mapsUrl(legTo.get(legKey)!.from, legTo.get(legKey)!.to)}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={t.transit.openWayInMaps(name)}
                    >
                      {t.transit.openInMaps}
                      <ArrowSquareOutIcon size={12} aria-hidden="true" />
                    </a>
                  )}
                </li>
              )}
              <li
                className="stop"
                data-visit={id ?? undefined}
                data-visited={(id != null && visited.has(id)) || undefined}
                data-active={legKey != null && active === legKey}
                aria-label={name}
              >
                <span
                  className={
                    number
                      ? 'stop-number'
                      : stop.kind === 'accommodation'
                        ? 'stop-number accommodation'
                        : 'stop-number meal'
                  }
                  aria-hidden={!number}
                >
                  {number ??
                    (stop.kind === 'accommodation' ? (
                      <HouseIcon size={14} weight="bold" />
                    ) : (
                      <ForkKnifeIcon size={14} weight="bold" />
                    ))}
                </span>
                <div className="stop-body">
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
                          <PlaceThumb src={photo} category={place.category_code} />
                          {name}
                        </button>
                      ) : (
                        name
                      )}
                    </h3>
                    <span className="stop-cost">{stopCost(route, stop)}</span>
                  </div>
                  <p className="hint">{category ? `${category} · ${times}` : times}</p>
                  {payment && <p className="hint stop-payment">{payment}</p>}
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
                  {id != null && number != null && (
                    <VisitedButton
                      route={route}
                      placeId={id}
                      name={name}
                      visited={visited.has(id)}
                      disabled={busy}
                      onChange={markAs}
                      reload={reload}
                    />
                  )}
                  {stop.explanation && <Explanation {...explain(stop.explanation)} />}
                  <Warnings
                    warnings={stopWarnings.filter((w) => w.code !== 'TRAVEL_ESTIMATED')}
                    placeName={name}
                  />
                </div>
              </li>
            </Fragment>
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

/**
 * Asks for the route's suggestions once it is shown, and again after each change, for the
 * version on the page (FR-69). Suggestions belong to one route ID and version: as soon as the
 * page shows another one, in the same render, they are gone, because a change can move a leg's
 * departure, ends, walk or travel mode (#219 re-review, Celil 2); asking again is quick, as the
 * API keeps Google's answers. A trip by car asks too: the suggestions are information only and
 * never change its times or costs (SC-11, R17 #177). A change aborts the request still running;
 * an answer for another version, or one that comes after a change, is dropped (#219 review:
 * Celil 3, Hikmet 3, 4).
 */
function useTransit(route: StoredRoute, loadTransit: TransitLoader): TransitState {
  const shownKey = `${route.id}:${route.version}`
  const [answer, setAnswer] = useState<{ key: string; state: TransitState }>()
  const current = useRef(route)
  current.current = route
  useEffect(() => {
    const shown = current.current
    const key = `${shown.id}:${shown.version}`
    const controller = new AbortController()
    loadTransit(shown, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return
        const data = result.ok && result.data.version === shown.version ? result.data : undefined
        // Without an answer for any leg the page says once that there is none, unless Google's
        // limit refused them: then each leg says so (SC-11).
        const usable = data?.available || data?.legs.some((l) => l.status === 'limit_reached')
        setAnswer({ key, state: data && usable ? { status: 'ready', data } : { status: 'off' } })
      },
      () => !controller.signal.aborted && setAnswer({ key, state: { status: 'off' } }),
    )
    return () => controller.abort()
  }, [route.id, route.version, loadTransit])
  return answer?.key === shownKey ? answer.state : { status: 'loading' }
}

/**
 * Asks for the shown day's ways along the streets, once per day of a version (FR-80, CR-20). The
 * map draws straight lines until they arrive. A failure is no message: the straight lines stay,
 * and the day is asked again when it is shown again. An answer belongs to one route, version and
 * day, so a changed route never gets an old way.
 */
function usePaths(route: StoredRoute, day: number, loadPaths: PathsLoader): DayPaths | undefined {
  const key = `${route.id}:${route.version}:${day}`
  const [answers, setAnswers] = useState<Record<string, DayPaths>>({})
  const current = useRef({ route, answers })
  current.current = { route, answers }
  useEffect(() => {
    const { route: shown, answers: known } = current.current
    if (known[key]) return
    const controller = new AbortController()
    loadPaths(shown, day, controller.signal).then(
      (result) => {
        if (controller.signal.aborted || !result.ok) return
        const { data } = result
        // An empty answer is not kept: the service may have been busy, so the day is asked again
        // when it is shown again. The server remembers the legs that have no way.
        if (data.version === shown.version && data.day_number === day && data.legs.length)
          setAnswers((all) => ({ ...all, [key]: data }))
      },
      () => undefined,
    )
    return () => controller.abort()
  }, [key, day, loadPaths])
  return answers[key]
}

/**
 * The explanations in the language of the page (FR-24, NFR-31, CR-26). The LLM wrote them in the
 * language chosen then; when the route has some in the other one, their translations are asked
 * for once per language, and again only when an edit brings a new text. A translation belongs to
 * its original text, so it stays right after an edit or an undo. Until it is there, and after a
 * failure, the original is shown: a reason in the other language helps more than none.
 */
function useExplanations(
  route: StoredRoute,
  load: ExplanationsLoader,
): (original: string) => Shown {
  const language = useLanguage()
  const [translations, setTranslations] = useState<Record<Language, Record<string, string>>>({
    en: {},
    tr: {},
  })
  const [waiting, setWaiting] = useState<Language[]>([]) // one entry per request on its way
  const asked = useRef<Record<Language, Set<string>>>({ en: new Set(), tr: new Set() })
  const foreign = route.explanation_languages?.some((l) => l !== language) ?? false
  const originals = route.route.days.flatMap((d) => d.stops.flatMap((s) => s.explanation ?? []))
  const current = useRef({ route, originals })
  current.current = { route, originals }
  const key = JSON.stringify(originals)
  useEffect(() => {
    const { route: shown, originals: texts } = current.current
    const known = asked.current[language]
    if (!foreign || texts.every((text) => known.has(text))) return
    texts.forEach((text) => known.add(text))
    // Asked again when the language is chosen again or the route is opened again.
    const forget = () => texts.forEach((text) => known.delete(text))
    setWaiting((all) => [...all, language])
    load(shown, language)
      .then((result) => {
        if (!result.ok || result.data.status !== 'complete') forget()
        if (!result.ok) return
        const found = result.data.translations.map((t) => [t.original, t.text] as const)
        setTranslations((all) => ({
          ...all,
          [language]: { ...all[language], ...Object.fromEntries(found) },
        }))
      }, forget)
      .finally(() => setWaiting((all) => all.filter((_, i) => i !== all.indexOf(language))))
  }, [language, foreign, key, load])
  return (original) => {
    const text = translations[language][original]
    if (text !== undefined) return { text, state: 'translated' }
    return { text: original, state: waiting.includes(language) ? 'translating' : 'original' }
  }
}

/** An explanation as the page shows it now. */
type Shown = { text: string; state: 'original' | 'translating' | 'translated' }

/** Why the place is in the route; the block shimmers while its translation is on its way. */
function Explanation({ text, state }: Shown) {
  const look = state === 'original' ? 'stop-why' : `stop-why is-${state}`
  return (
    <p className={look} aria-busy={state === 'translating' || undefined}>
      {text}
    </p>
  )
}

/** "Looking up public transport…", the source's absence, or the Google credit for the list. */
function TransitStatus({ state, dayNumber }: { state: TransitState; dayNumber: number }) {
  const t = useTexts().transit
  const data = shownTransit(state)
  if (data) {
    // While asking again, the kept suggestions stay without a new announcement.
    const suggested = data.legs.some((l) => l.day_number === dayNumber && l.suggestion)
    return suggested ? <p className="hint transit-status">{t.via}</p> : null
  }
  return (
    // A live region, not a status: the map's own status stays the page's only one.
    <p aria-live="polite" className="hint transit-status">
      {state.status === 'loading' ? t.loading : t.unavailable}
    </p>
  )
}

/** The suggestion under a leg, or the short notice that says why there is none (FR-69). */
function LegTransit({
  transit,
  dayNumber,
  position,
}: {
  transit?: RouteTransit
  dayNumber: number
  position: number
}) {
  useTexts()
  const leg = transit?.legs.find((l) => l.day_number === dayNumber && l.to_position === position)
  if (!leg) return null
  if (leg.status !== 'suggested' || !leg.suggestion)
    return (
      <span className="stop-transit stop-transit-none">
        <InfoIcon size={13} aria-hidden="true" />
        {legNotice(leg.status === 'suggested' ? 'unavailable' : leg.status)}
      </span>
    )
  const { stops, meta } = suggestionParts(leg.suggestion)
  // The same layout as the map's window: line badges, where to get on and off, time and stops.
  return (
    <span className="stop-transit">
      <span className="visually-hidden">{suggestionText(leg.suggestion)}</span>
      <span className="leg-badges" aria-hidden="true">
        {leg.suggestion.lines.map((line, i) => (
          <Fragment key={i}>
            {i > 0 && <span className="leg-then">›</span>}
            <span
              className="leg-badge"
              style={{
                background: lineColors(line.color).badge,
                color: lineColors(line.color).text,
              }}
            >
              {badgeName(line)}
            </span>
          </Fragment>
        ))}
      </span>
      {stops && (
        <span className="transit-stops" aria-hidden="true">
          {stops}
        </span>
      )}
      <span className="transit-meta" aria-hidden="true">
        {meta}
      </span>
      {leg.estimated && <span className="transit-estimated">{texts().transit.estimated}</span>}
    </span>
  )
}

function Stat({ label, value, over }: { label: string; value: string; over?: boolean }) {
  return (
    <div className="stat" data-over={over || undefined}>
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  )
}

/** A stop's warnings name the stop's place; a warning with its own `place_id` (FR-41) names that
 * place from `places`. */
function Warnings({
  warnings,
  placeName: stopName,
  places,
}: {
  warnings: RouteWarning[]
  placeName?: string
  places?: StoredRoute['places']
}) {
  if (warnings.length === 0) return null
  const nameOf = (warning: RouteWarning) => {
    const place = warning.place_id == null ? undefined : places?.[String(warning.place_id)]
    return place ? placeName(place) : stopName
  }
  return (
    <ul className="warnings">
      {warnings.map((warning, index) => (
        <li key={`${warning.code}-${index}`} className="warn">
          <WarningIcon size={16} aria-hidden="true" />
          <span>{warningText(warning, { placeName: nameOf(warning) })}</span>
        </li>
      ))}
    </ul>
  )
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

/** Princes' Islands (Adalar) are car-free: distinguish sea crossings from same-island rides. */
function isPrincesIsland([lat, lon]: readonly [number, number]): boolean {
  if (lat < 40.8 || lat > 40.925 || lon < 28.97 || lon > 29.155) return false
  const straitLat = 40.935 - Math.max(0, lon - 29.04) * 0.5
  return lat <= straitLat
}

function approxKm(a: readonly [number, number], b: readonly [number, number]): number {
  const dLat = (b[0] - a[0]) * 111.32
  const dLon = (b[1] - a[1]) * 111.32 * Math.cos(((a[0] + b[0]) * Math.PI) / 360)
  return Math.hypot(dLat, dLon)
}

function isFerryCrossing(
  from: readonly [number, number],
  to: readonly [number, number],
): boolean {
  const fromIsland = isPrincesIsland(from)
  const toIsland = isPrincesIsland(to)
  if (!fromIsland && !toIsland) return false
  // Mainland <-> island, or two different islands (>3.2 km apart), requires a ferry.
  return fromIsland !== toIsland || approxKm(from, to) > 3.2
}

/** "Walk 8 min", "From your accommodation · by taxi or car 25 min · estimated". */
function leg(
  stop: RouteStop,
  fromAccommodation: boolean,
  estimated: boolean,
  ferryCrossing = false,
  isTransitRoute = false,
): string {
  const t = texts().route
  if (ferryCrossing) {
    return fromAccommodation ? t.fromStay(t.ferryCrossing) : t.ferryCrossing
  }
  const time = duration(stop.travel_minutes_from_previous ?? 0)
  const move =
    stop.travel_mode === 'driving'
      ? isTransitRoute
        ? t.transitLeg(time)
        : t.drive(time)
      : t.walk(time)
  const text = fromAccommodation ? t.fromStay(move) : move
  return estimated ? t.estimated(text) : text
}
