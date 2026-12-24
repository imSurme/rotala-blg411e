import { GlassCard, GlassTabs } from '@/components/ui/glass'
import { submitAction } from '@/components/ui/formSubmit'
import { Action } from '@/components/ui/Action'
import { Destination } from '@/components/layout/Destination'
import {
  CheckIcon,
  MapPinIcon,
  CompassIcon,
  CalendarBlankIcon,
  CoinsIcon,
  MinusIcon,
  PlusIcon,
  WarningCircleIcon,
} from '@phosphor-icons/react'
import { Suspense, lazy, useEffect, useRef, useState, type ReactNode } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/trips'

import { messageText, useTexts } from '@/i18n'
import { en } from '@/i18n/en'

import { BUDGET_FORMAT_MESSAGE, DAILY_ESTIMATE_TRY, normalizeBudget } from './budget'
import { InterestIcon } from './icons'
import { PlacePicker } from './PlacePicker'
import { PlanningPhotos } from './PlanningPhotos'
import {
  dateRange,
  formatLira,
  parseBudget,
  todayInIstanbul,
  untilIstanbulMidnight,
} from './summary'
import {
  BUDGET_LEVELS,
  INTERESTS,
  PACES,
  TRANSPORT_MODES,
  VISITOR_TYPES,
  type Accommodation,
  type BudgetLevel,
  type FieldErrors,
  type Interest,
  type Pace,
  type SubmitResult,
  type TransportMode,
  type TripPlace,
  type TripRequest,
} from './types'
import { usePlanningShow } from './usePlanningShow'

const StayPicker = lazy(() => import('./StayPicker'))
const MIN_DAYS = 1
const MAX_DAYS = 7

const EMPTY_REQUEST: TripRequest = {
  start_date: '',
  day_count: null,
  budget_try: '',
  budget_level: '',
  pace: '',
  visitor_type: 'foreign',
  transport_mode: 'driving',
  interests: [],
}

/** The traveler's usual choices (CR-19); null or an empty list is no preference. */
export interface TripDefaults {
  budget_level: BudgetLevel | null
  pace: Pace | null
  transport_mode: TransportMode | null
  interests: Interest[]
}

/** `request` with the defaults in every field the traveler has not changed. */
function withDefaults(
  request: TripRequest,
  defaults: TripDefaults | undefined,
  touched: ReadonlySet<string>,
): TripRequest {
  const own = <K extends keyof TripDefaults>(field: K, value: TripRequest[K]) =>
    touched.has(field) ? request[field] : value
  return {
    ...request,
    budget_level: own('budget_level', defaults?.budget_level ?? EMPTY_REQUEST.budget_level),
    pace: own('pace', defaults?.pace ?? EMPTY_REQUEST.pace),
    transport_mode: own('transport_mode', defaults?.transport_mode ?? EMPTY_REQUEST.transport_mode),
    interests: own(
      'interests',
      INTERESTS.filter((interest) => defaults?.interests.includes(interest)),
    ),
  }
}

interface TripFormProps {
  /** The form starts with these; they may arrive, or change, after it is shown. */
  defaults?: TripDefaults
  /** The places the traveler chose for this trip (CR-19). */
  places?: TripPlace[]
  onPlaces?: (places: TripPlace[]) => void
  onSubmit: (request: TripRequest) => Promise<SubmitResult & { open?: () => void }>
  /** Whether the page with the form is the open one. */
  shown?: boolean
}

/**
 * One form for the whole trip request, with a live summary of the trip next to the button. The
 * API checks the values (FR-19); the calendar only leaves out past dates (#179), and the form shows each message next to its field and keeps what
 * the traveler entered.
 * It starts with the traveler's saved preferences, which never replace a choice made here (CR-19).
 * Implements FR-18, FR-20 and FR-21.
 */
export function TripForm({
  defaults,
  places = [],
  onPlaces = () => {},
  onSubmit,
  shown = true,
}: TripFormProps) {
  const t = useTexts()
  const [request, setRequest] = useState<TripRequest>(() =>
    withDefaults(EMPTY_REQUEST, defaults, new Set()),
  )
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set())
  const [applied, setApplied] = useState(defaults)
  if (defaults !== applied) {
    setApplied(defaults)
    setRequest(withDefaults(request, defaults, touched))
  }
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [submitting, setSubmitting] = useState(false)
  const [planned, setPlanned] = useState(false)
  const [picking, setPicking] = useState(false)
  const [today, setToday] = useState(todayInIstanbul)
  const root = useRef<HTMLFormElement>(null)
  const show = usePlanningShow(!shown ? 'off' : submitting ? 'on' : planned ? 'held' : 'off', root)
  // A page left open, or a field left focused, past midnight offers no longer yesterday (FR-19).
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const atMidnight = () => {
      setToday(todayInIstanbul())
      timer = setTimeout(atMidnight, untilIstanbulMidnight() + 1000)
    }
    timer = setTimeout(atMidnight, untilIstanbulMidnight() + 1000)
    return () => clearTimeout(timer)
  }, [])
  // Only after an answer: an error removed while the traveler types must not move the focus (#240).
  useEffect(() => {
    if (submitting || !root.current || root.current.closest('[hidden]')) return
    const invalid = root.current.querySelector<HTMLElement>(
      '[aria-invalid=true],fieldset[aria-describedby] [role=radio],fieldset[aria-describedby] input',
    )
    if (invalid) {
      invalid.scrollIntoView?.({ block: 'center' })
      invalid.focus({ preventScroll: true })
    }
  }, [submitting])

  // State updates are not visible to a second click in the same tick; the ref is (FR-21).
  const inFlight = useRef(false)

  function update<K extends keyof TripRequest>(field: K, value: TripRequest[K]) {
    setRequest((current) => ({ ...current, [field]: value }))
    setTouched((current) => new Set(current).add(field))
    clearError(field)
  }

  /** A changed field loses its old message; the messages of the other fields stay (#240). */
  function clearError(field: keyof TripRequest) {
    setFieldErrors((current) => ({ ...current, [field]: undefined }))
  }

  /** The API's message is about the point, so a new name does not remove it (#240). */
  function changeStay(stay: Accommodation | undefined) {
    const old = request.accommodation
    setRequest((current) => ({ ...current, accommodation: stay }))
    if (stay?.lat !== old?.lat || stay?.lon !== old?.lon) clearError('accommodation')
  }

  function stepDays(delta: number) {
    setRequest((current) => {
      const days = current.day_count ?? (delta > 0 ? MIN_DAYS - 1 : MIN_DAYS + 1)
      return { ...current, day_count: Math.min(MAX_DAYS, Math.max(MIN_DAYS, days + delta)) }
    })
    clearError('day_count')
  }

  function toggleInterest(interest: Interest, checked: boolean) {
    setRequest((current) => ({
      ...current,
      interests: checked
        ? INTERESTS.filter((i) => i === interest || current.interests.includes(i))
        : current.interests.filter((i) => i !== interest),
    }))
    setTouched((current) => new Set(current).add('interests'))
    clearError('interests')
  }

  async function handleSubmit() {
    if (inFlight.current) return false
    setMessage(undefined)
    setFieldErrors({})
    if (request.budget_try.trim() !== '' && normalizeBudget(request.budget_try) === null) {
      setFieldErrors({ budget_try: BUDGET_FORMAT_MESSAGE })
      // The button may be far from the field (summary card, bottom bar on phones).
      const input = document.getElementById('budget_try')
      input?.scrollIntoView?.({ block: 'center' })
      input?.focus({ preventScroll: true })
      return false
    }
    inFlight.current = true
    setSubmitting(true)
    setPlanned(false)
    try {
      const stay = request.accommodation
      const payload = { ...request }
      if (places.length > 0) payload.required_place_ids = places.map((place) => place.place_id)
      if (stay) payload.accommodation = { ...stay, name: stay.name?.trim() || null }
      const result = await onSubmit(payload)
      // After a 401 the app shows the login page; the form keeps its values and messages.
      if (!result.ok && result.loginNeeded) return false
      setPlanned(result.ok)
      setFieldErrors(result.ok ? {} : result.fieldErrors)
      if (!result.ok) setMessage(formMessage(result))
      return result.ok ? (result.open ?? true) : false
    } catch {
      setFieldErrors({})
      setMessage(SOMETHING_WENT_WRONG)
      return false
    } finally {
      inFlight.current = false
      setSubmitting(false)
    }
  }

  const errorId = (field: string) => (fieldErrors[field] ? `${field}-error` : undefined)
  const describedBy = (...ids: (string | undefined)[]) => ids.filter(Boolean).join(' ') || undefined

  const dates = dateRange(request.start_date, request.day_count)
  const budget = parseBudget(request.budget_try)
  const days = request.day_count
  const level = request.budget_level
  const validDays = days !== null && Number.isInteger(days) && days >= MIN_DAYS && days <= MAX_DAYS
  const estimate = level && validDays ? DAILY_ESTIMATE_TRY[level] * days : null
  const budgetTooLow = budget !== null && estimate !== null && budget < estimate
  // A lower level is worth suggesting only if the lowest one fits the budget.
  const lowerLevelHelps =
    budgetTooLow && level !== 'economy' && budget >= DAILY_ESTIMATE_TRY.economy * days!

  return (
    <form ref={root} className="trip" onSubmit={submitAction} noValidate>
      <Destination photos={<PlanningPhotos photo={show?.photo} active={!!show} />}>
        <p className="city-title">{t.app.city}</p>
        {/* The status line next to the button is the one screen readers get. */}
        <div className="planning-line" aria-hidden="true">
          <div>
            {t.form.planningLines.map((text, i) => (
              <p key={i} data-on={show?.line === i || undefined}>
                {text}
              </p>
            ))}
          </div>
        </div>
        <GlassCard
          role="complementary"
          className="summary rounded-[23px]"
          aria-label={t.form.summary}
          tint={0.65}
          blur={12}
          optics={{ borderColor: '#ffffff', borderAlpha: 0.45, borderWidth: 1 }}
        >
          <div>
            <CalendarBlankIcon aria-hidden="true" />
            <p>
              {t.form.travelDates}
              <strong>{dates ?? t.form.chooseDates}</strong>
            </p>
          </div>
          <div>
            <CoinsIcon aria-hidden="true" />
            <p>
              {t.form.budget}
              <strong>{budget ? formatLira(budget) : t.form.setBudget}</strong>
              {budget && days && days >= 1 && days <= 7 ? (
                <small>{t.form.aDay(formatLira(Math.round(budget / days)))}</small>
              ) : null}
            </p>
          </div>
          <div>
            <CompassIcon aria-hidden="true" />
            <p>
              {t.form.interests}
              <strong>{t.form.selected(request.interests.length)}</strong>
            </p>
          </div>
        </GlassCard>
      </Destination>
      <div className="trip-sections">
        <h1>{t.form.heading}</h1>
        <Section id="When" title={t.form.when} hint={t.form.whenHint}>
          <div className="row">
            <div className="field">
              <label htmlFor="start_date">{t.form.startDate}</label>
              <input
                id="start_date"
                className="input"
                type="date"
                min={today}
                value={request.start_date}
                aria-invalid={!!fieldErrors.start_date}
                aria-describedby={errorId('start_date')}
                // A sleeping computer may have missed the midnight timer.
                onFocus={() => setToday(todayInIstanbul())}
                onChange={(e) => update('start_date', e.target.value)}
              />
              <FieldError field="start_date" errors={fieldErrors} />
            </div>
            <div className="field">
              <label htmlFor="day_count">{t.form.dayCount}</label>
              <div className="stepper">
                <button
                  type="button"
                  className="step"
                  aria-label={t.form.fewerDays}
                  disabled={days !== null && days <= MIN_DAYS}
                  onClick={() => stepDays(-1)}
                >
                  <MinusIcon size={16} weight="bold" aria-hidden="true" />
                </button>
                <input
                  id="day_count"
                  type="number"
                  inputMode="numeric"
                  min={MIN_DAYS}
                  max={MAX_DAYS}
                  placeholder="–"
                  value={days ?? ''}
                  aria-invalid={!!fieldErrors.day_count}
                  aria-describedby={errorId('day_count')}
                  onChange={(e) =>
                    update('day_count', e.target.value === '' ? null : Number(e.target.value))
                  }
                />
                <button
                  type="button"
                  className="step"
                  aria-label={t.form.moreDays}
                  disabled={days !== null && days >= MAX_DAYS}
                  onClick={() => stepDays(1)}
                >
                  <PlusIcon size={16} weight="bold" aria-hidden="true" />
                </button>
              </div>
              <FieldError field="day_count" errors={fieldErrors} />
            </div>
          </div>
        </Section>

        <Section
          id="Budget"
          title={t.form.budget}
          liveHint
          hint={
            level
              ? t.form.budgetLevelHint(formatLira(DAILY_ESTIMATE_TRY[level]))
              : t.form.budgetHint
          }
        >
          <div className="field">
            <label htmlFor="budget_try">{t.form.budgetTl}</label>
            <div className="money">
              <span aria-hidden="true">₺</span>
              <input
                id="budget_try"
                className="input"
                type="text"
                inputMode="decimal"
                autoComplete="off"
                placeholder={t.form.budgetExample}
                value={request.budget_try}
                aria-invalid={!!fieldErrors.budget_try}
                aria-describedby={describedBy(errorId('budget_try'), 'budget-note')}
                onChange={(e) => update('budget_try', e.target.value)}
              />
            </div>
            <FieldError field="budget_try" errors={fieldErrors} />
            <div id="budget-note" className="hint">
              {t.form.budgetNote}
              {/* Always on the page, so the hint is announced while the focus is on another field. */}
              <div aria-live="polite">
                {budgetTooLow && (
                  <p className="warn">
                    {t.form.budgetTooLow(formatLira(estimate), lowerLevelHelps)}
                  </p>
                )}
              </div>
            </div>
          </div>

          <Choices
            legend={t.form.budgetLevel}
            name="budget_level"
            options={BUDGET_LEVELS}
            labels={t.form.budgetLevels}
            value={request.budget_level}
            errors={fieldErrors}
            onChange={(value) => update('budget_level', value)}
          />
        </Section>

        <Section id="Pace" title={t.form.pace} hint={t.form.paceHint}>
          <Choices
            legend={t.form.pace}
            name="pace"
            options={PACES}
            labels={t.form.paces}
            hints={t.form.paceHints}
            hideLegend
            value={request.pace}
            errors={fieldErrors}
            onChange={(value) => update('pace', value)}
          />
        </Section>

        <Section id="Visitor type" title={t.form.visitorType} hint={t.form.visitorHint}>
          <Choices
            legend={t.form.visitorType}
            name="visitor_type"
            options={VISITOR_TYPES}
            labels={t.form.visitorTypes}
            hideLegend
            value={request.visitor_type}
            errors={fieldErrors}
            onChange={(value) => update('visitor_type', value)}
          />
        </Section>

        <Section id="Transport" title={t.form.transportMode} hint={t.form.transportHint}>
          <Choices
            legend={t.form.transportMode}
            name="transport_mode"
            options={TRANSPORT_MODES}
            labels={t.form.transportModes}
            hideLegend
            value={request.transport_mode}
            errors={fieldErrors}
            onChange={(value) => update('transport_mode', value)}
          />
        </Section>

        <Section id="Interests" title={t.form.interests} hint={t.form.interestsHint}>
          <fieldset className="field" aria-describedby={errorId('interests')}>
            <legend className="visually-hidden">{t.form.interests}</legend>
            <div className="pills">
              {INTERESTS.map((value) => (
                <label key={value} className="pill">
                  <input
                    type="checkbox"
                    value={value}
                    checked={request.interests.includes(value)}
                    onChange={(e) => toggleInterest(value, e.target.checked)}
                  />
                  <InterestIcon interest={value} />
                  {t.categories[value]}
                  {request.interests.includes(value) && (
                    <CheckIcon size={14} weight="bold" aria-hidden="true" />
                  )}
                </label>
              ))}
            </div>
            <FieldError field="interests" errors={fieldErrors} />
          </fieldset>
        </Section>
        <Section id="Places" title={t.form.places} hint={t.form.placesHint}>
          <PlacePicker places={places} onPlaces={onPlaces} disabled={submitting} />
        </Section>
        <Section id="Stay" title={t.form.stay} hint={t.form.stayHint}>
          <button
            type="button"
            aria-expanded={picking}
            aria-invalid={!!fieldErrors.accommodation}
            aria-describedby={errorId('accommodation')}
            className="chip-button stay-trigger"
            onClick={() => setPicking(!picking)}
          >
            <MapPinIcon size={18} aria-hidden="true" />
            <span>{request.accommodation ? t.form.changeStay : t.form.chooseOnMap}</span>
          </button>
          {picking && (
            <Suspense fallback={<p>{t.form.loadingMap}</p>}>
              <StayPicker
                value={request.accommodation}
                choose={(point) => {
                  changeStay(point)
                  setPicking(false)
                }}
              />
            </Suspense>
          )}
          {request.accommodation && (
            <div className="stay-selected">
              <label className="field">
                {t.form.stayName}
                <input
                  className="input"
                  maxLength={200}
                  value={request.accommodation.name ?? ''}
                  onChange={(e) =>
                    changeStay({ ...request.accommodation!, name: e.target.value })
                  }
                />
              </label>
              <button
                type="button"
                className="inline-link"
                onClick={() => {
                  changeStay(undefined)
                  setPicking(false)
                }}
              >
                {t.form.removeStay}
              </button>
            </div>
          )}
          {fieldErrors.accommodation && (
            <p role="alert" className="field-error" id="accommodation-error">
              {messageText(fieldErrors.accommodation)}
            </p>
          )}
        </Section>
        <div className="submit-row">
          {message && (
            <p role="alert" className="form-error">
              {messageText(message)}
            </p>
          )}
          <strong>
            {days && days >= 1 && days <= 7 ? t.common.days(days) : t.form.anyDays}{' '}
            {budget && ' · ' + formatLira(budget)}
          </strong>
          <Action plan run={handleSubmit} label={t.form.plan} busy={submitting} />
          <p role="status" className="progress">
            {submitting ? t.form.planning : ''}
          </p>
        </div>
      </div>
    </form>
  )
}

interface SectionProps {
  /** The name the styles use, whatever the language. */
  id: string
  title: string
  hint?: string
  /** Whether the hint changes with a choice, so a screen reader should hear the new one. */
  liveHint?: boolean
  children: ReactNode
}

function Section({ id, title, hint, liveHint, children }: SectionProps) {
  return (
    <section className="section" data-section={id}>
      <div className="section-head">
        <h2>{title}</h2>
        {hint && (
          <p className="hint" aria-live={liveHint ? 'polite' : undefined}>
            {hint}
          </p>
        )}
      </div>
      {children}
    </section>
  )
}

/** Fields with a control on the form; their messages are shown next to them. */
const FORM_FIELDS = new Set([...Object.keys(EMPTY_REQUEST), 'accommodation'])

/**
 * The message above the button for a refused request: the answer's own message, else the
 * message of a field the form has no control for, else
 * a plain message when no field message can be shown, so a refusal never shows nothing (FR-19).
 */
function formMessage(result: Extract<SubmitResult, { ok: false }>): string | undefined {
  if (result.message) return result.message
  const entries = Object.entries(result.fieldErrors).filter(([, text]) => text)
  const elsewhere = entries.find(([field]) => !FORM_FIELDS.has(field))
  if (elsewhere) return elsewhere[1]
  return entries.length === 0 ? SOMETHING_WENT_WRONG : undefined
}

/** The API's message for a field; for an empty one, what to do there instead of "Field required". */
function FieldError({ field, errors }: { field: string; errors: FieldErrors }) {
  const required: Partial<Record<string, string>> = useTexts().form.required
  const error = errors[field]
  if (!error) return null
  return (
    <p id={`${field}-error`} className="field-error">
      <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
      {(error === en.messages.required && required[field]) || messageText(error)}
    </p>
  )
}

interface ChoicesProps<V extends string> {
  legend: string
  name: string
  options: readonly V[]
  labels: Record<V, string>
  hints?: Record<V, string>
  value: V | ''
  errors: FieldErrors
  onChange: (value: V) => void
  /** Hide the legend when the section title already says it. */
  hideLegend?: boolean
}

/** A radio group drawn as selectable cards. */
function Choices<V extends string>({
  legend,
  name,
  options,
  labels,
  hints,
  value,
  errors,
  onChange,
  hideLegend = false,
}: ChoicesProps<V>) {
  return (
    <fieldset className="field" aria-describedby={errors[name] ? `${name}-error` : undefined}>
      <legend className={hideLegend ? 'visually-hidden' : undefined}>{legend}</legend>
      <GlassTabs<V>
        aria-label={legend}
        size="lg"
        value={value || null}
        onValueChange={onChange}
        className={hints ? 'choices pace-track' : 'choices choices-compact'}
        highlightClassName="bg-white"
        options={options.map((option) => ({
          value: option,
          'aria-label': labels[option],
          label: (
            <>
              {labels[option]}
              {hints && <span className="choice-hint">{hints[option]}</span>}
            </>
          ),
        }))}
      />
      <FieldError field={name} errors={errors} />
    </fieldset>
  )
}
