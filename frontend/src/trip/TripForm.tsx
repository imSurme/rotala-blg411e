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

import { BUDGET_FORMAT_MESSAGE, normalizeBudget } from './budget'
import { InterestIcon } from './icons'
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
  VISITOR_TYPES,
  type FieldErrors,
  type Interest,
  type SubmitResult,
  type TripRequest,
} from './types'

const StayPicker = lazy(() => import('./StayPicker'))
const MIN_DAYS = 1
const MAX_DAYS = 7

const PACE_HINTS: Record<Exclude<TripRequest['pace'], ''>, string> = {
  relaxed: 'Fewer stops, more time at each',
  normal: 'A balanced day',
  intensive: 'As many stops as fit',
}

const EMPTY_REQUEST: TripRequest = {
  start_date: '',
  day_count: null,
  budget_try: '',
  budget_level: '',
  pace: '',
  visitor_type: 'foreign',
  interests: [],
}

interface TripFormProps {
  onSubmit: (request: TripRequest) => Promise<SubmitResult & { open?: () => void }>
}

/**
 * One form for the whole trip request, with a live summary of the trip next to the button. The
 * API checks the values (FR-19); the calendar only leaves out past dates (#179), and the form shows each message next to its field and keeps what
 * the traveler entered.
 * Implements FR-18, FR-20 and FR-21.
 */
export function TripForm({ onSubmit }: TripFormProps) {
  const [request, setRequest] = useState<TripRequest>(EMPTY_REQUEST)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [submitting, setSubmitting] = useState(false)
  const [picking, setPicking] = useState(false)
  const [today, setToday] = useState(todayInIstanbul)
  const root = useRef<HTMLFormElement>(null)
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
  useEffect(() => {
    if (submitting || !root.current || root.current.closest('[hidden]')) return
    const invalid = root.current.querySelector<HTMLElement>(
      '[aria-invalid=true],fieldset[aria-describedby] [role=radio],fieldset[aria-describedby] input',
    )
    if (invalid) {
      invalid.scrollIntoView?.({ block: 'center' })
      invalid.focus({ preventScroll: true })
    }
  }, [fieldErrors, submitting])

  // State updates are not visible to a second click in the same tick; the ref is (FR-21).
  const inFlight = useRef(false)

  function update<K extends keyof TripRequest>(field: K, value: TripRequest[K]) {
    setRequest((current) => ({ ...current, [field]: value }))
  }

  function stepDays(delta: number) {
    setRequest((current) => {
      const days = current.day_count ?? (delta > 0 ? MIN_DAYS - 1 : MIN_DAYS + 1)
      return { ...current, day_count: Math.min(MAX_DAYS, Math.max(MIN_DAYS, days + delta)) }
    })
  }

  function toggleInterest(interest: Interest, checked: boolean) {
    setRequest((current) => ({
      ...current,
      interests: checked
        ? INTERESTS.map((i) => i.value).filter(
            (i) => i === interest || current.interests.includes(i),
          )
        : current.interests.filter((i) => i !== interest),
    }))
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
    try {
      const stay = request.accommodation
      const payload = { ...request }
      if (stay) payload.accommodation = { ...stay, name: stay.name?.trim() || null }
      const result = await onSubmit(payload)
      // After a 401 the app shows the login page; the form keeps its values and messages.
      if (!result.ok && result.loginNeeded) return false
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

  return (
    <form ref={root} className="trip" onSubmit={submitAction} noValidate>
      <Destination>
        <p className="city-title">Istanbul</p>
        <GlassCard
          role="complementary"
          className="summary rounded-[23px]"
          aria-label="Your trip"
          tint={0.65}
          blur={12}
          optics={{ borderColor: '#ffffff', borderAlpha: 0.45, borderWidth: 1 }}
        >
          <div>
            <CalendarBlankIcon aria-hidden="true" />
            <p>
              Travel dates<strong>{dates ?? 'Choose dates'}</strong>
            </p>
          </div>
          <div>
            <CoinsIcon aria-hidden="true" />
            <p>
              Budget<strong>{budget ? formatLira(budget) : 'Set budget'}</strong>
              {budget && days && days >= 1 && days <= 7 ? (
                <small>About {formatLira(Math.round(budget / days))} a day</small>
              ) : null}
            </p>
          </div>
          <div>
            <CompassIcon aria-hidden="true" />
            <p>
              Interests<strong>{request.interests.length} selected</strong>
            </p>
          </div>
        </GlassCard>
      </Destination>
      <div className="trip-sections">
        <h1>Trip details</h1>
        <Section title="When" hint="Trips last 1 to 7 days.">
          <div className="row">
            <div className="field">
              <label htmlFor="start_date">Start date</label>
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
              <label htmlFor="day_count">Number of days</label>
              <div className="stepper">
                <button
                  type="button"
                  className="step"
                  aria-label="Fewer days"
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
                  aria-label="More days"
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

        <Section title="Budget" hint="Your spending style sets meal and transport estimates.">
          <div className="field">
            <label htmlFor="budget_try">Budget (TL)</label>
            <div className="money">
              <span aria-hidden="true">₺</span>
              <input
                id="budget_try"
                className="input"
                type="text"
                inputMode="decimal"
                autoComplete="off"
                placeholder="3000"
                value={request.budget_try}
                aria-invalid={!!fieldErrors.budget_try}
                aria-describedby={describedBy('budget-note', errorId('budget_try'))}
                onChange={(e) => update('budget_try', e.target.value)}
              />
            </div>
            <p id="budget-note" className="hint">
              Your total covers entry fees, meals and local transport for one traveler. It excludes
              accommodation and shopping.
            </p>
            <FieldError field="budget_try" errors={fieldErrors} />
          </div>

          <Choices
            legend="Budget level"
            name="budget_level"
            options={BUDGET_LEVELS}
            value={request.budget_level}
            errors={fieldErrors}
            onChange={(value) => update('budget_level', value)}
          />
        </Section>

        <Section title="Pace" hint="How full each day should be.">
          <Choices
            legend="Pace"
            name="pace"
            options={PACES}
            hints={PACE_HINTS}
            hideLegend
            value={request.pace}
            errors={fieldErrors}
            onChange={(value) => update('pace', value)}
          />
        </Section>

        <Section
          title="Visitor type"
          hint="Some museums charge foreign visitors and citizens different prices."
        >
          <Choices
            legend="Visitor type"
            name="visitor_type"
            options={VISITOR_TYPES}
            hideLegend
            value={request.visitor_type}
            errors={fieldErrors}
            onChange={(value) => update('visitor_type', value)}
          />
        </Section>

        <Section title="Interests" hint="Choose one or more">
          <fieldset className="field" aria-describedby={errorId('interests')}>
            <legend className="visually-hidden">Interests</legend>
            <div className="pills">
              {INTERESTS.map(({ value, label }) => (
                <label key={value} className="pill">
                  <input
                    type="checkbox"
                    value={value}
                    checked={request.interests.includes(value)}
                    onChange={(e) => toggleInterest(value, e.target.checked)}
                  />
                  <InterestIcon interest={value} />
                  {label}
                  {request.interests.includes(value) && (
                    <CheckIcon size={14} weight="bold" aria-hidden="true" />
                  )}
                </label>
              ))}
            </div>
            <FieldError field="interests" errors={fieldErrors} />
          </fieldset>
        </Section>
        <section className="stay">
          <button
            type="button"
            aria-expanded={picking}
            aria-invalid={!!fieldErrors.accommodation}
            aria-describedby={errorId('accommodation')}
            className="stay-trigger"
            onClick={() => setPicking(!picking)}
          >
            <MapPinIcon size={21} aria-hidden="true" />
            <span>{request.accommodation ? 'Change stay' : 'Choose on map'}</span>
          </button>
          <span className="hint">Accommodation · Optional</span>
          {picking && (
            <Suspense fallback={<p>Loading map…</p>}>
              <StayPicker
                value={request.accommodation}
                choose={(point) => {
                  update('accommodation', point)
                  setPicking(false)
                  setFieldErrors((e) => ({ ...e, accommodation: undefined }))
                }}
              />
            </Suspense>
          )}
          {request.accommodation && (
            <div className="stay-selected">
              <label className="field">
                Accommodation name
                <input
                  className="input"
                  maxLength={200}
                  value={request.accommodation.name ?? ''}
                  onChange={(e) =>
                    update('accommodation', { ...request.accommodation!, name: e.target.value })
                  }
                />
              </label>
              <button
                type="button"
                className="inline-link"
                onClick={() => {
                  update('accommodation', undefined)
                  setPicking(false)
                  setFieldErrors((e) => ({ ...e, accommodation: undefined }))
                }}
              >
                Remove accommodation
              </button>
            </div>
          )}
          {fieldErrors.accommodation && (
            <p role="alert" className="field-error" id="accommodation-error">
              {fieldErrors.accommodation}
            </p>
          )}
        </section>
        <div className="submit-row">
          {message && (
            <p role="alert" className="form-error">
              {message}
            </p>
          )}
          <strong>
            {days && days >= 1 && days <= 7 ? days + (days === 1 ? ' day' : ' days') : '1–7 days'}{' '}
            {budget && ' · ' + formatLira(budget)}
          </strong>
          <Action plan run={handleSubmit} label="Plan my trip" busy={submitting} />
          <p role="status" className="progress">
            {submitting ? 'Planning your route… This can take up to 30 seconds.' : ''}
          </p>
        </div>
      </div>
    </form>
  )
}

interface SectionProps {
  title: string
  hint?: string
  children: ReactNode
}

function Section({ title, hint, children }: SectionProps) {
  return (
    <section className="section" data-section={title}>
      <div className="section-head">
        <h2>{title}</h2>
        {hint && <p className="hint">{hint}</p>}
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

function FieldError({ field, errors }: { field: string; errors: FieldErrors }) {
  if (!errors[field]) return null
  return (
    <p id={`${field}-error`} className="field-error">
      <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
      {errors[field]}
    </p>
  )
}

interface ChoicesProps<V extends string> {
  legend: string
  name: string
  options: readonly { value: V; label: string }[]
  hints?: Partial<Record<V, string>>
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
          value: option.value,
          'aria-label': option.label,
          label: (
            <>
              {option.label}
              {hints && <span className="choice-hint">{hints[option.value]}</span>}
            </>
          ),
        }))}
      />
      <FieldError field={name} errors={errors} />
    </fieldset>
  )
}
