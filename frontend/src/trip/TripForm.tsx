import {
  CalendarBlankIcon,
  CoinsIcon,
  MinusIcon,
  PlusIcon,
  WarningCircleIcon,
} from '@phosphor-icons/react'
import { useId, useRef, useState, type FormEvent, type ReactNode } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/trips'

import { BUDGET_FORMAT_MESSAGE, normalizeBudget } from './budget'
import { InterestIcon } from './icons'
import { dateRange, formatLira, parseBudget } from './summary'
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
  onSubmit: (request: TripRequest) => Promise<SubmitResult>
}

/**
 * One form for the whole trip request, with a live summary of the trip next to the button. The
 * API checks the values (FR-19); the form shows each message next to its field and keeps what
 * the traveler entered.
 * Implements FR-18 (without the accommodation, which is picked on the map), FR-20 and FR-21.
 */
export function TripForm({ onSubmit }: TripFormProps) {
  const [request, setRequest] = useState<TripRequest>(EMPTY_REQUEST)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [submitting, setSubmitting] = useState(false)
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
        ? INTERESTS.map((i) => i.value).filter((i) => i === interest || current.interests.includes(i))
        : current.interests.filter((i) => i !== interest),
    }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    setMessage(undefined)
    if (request.budget_try.trim() !== '' && normalizeBudget(request.budget_try) === null) {
      setFieldErrors({ budget_try: BUDGET_FORMAT_MESSAGE })
      // The button may be far from the field (summary card, bottom bar on phones).
      const input = document.getElementById('budget_try')
      input?.scrollIntoView?.({ block: 'center' })
      input?.focus({ preventScroll: true })
      return
    }
    inFlight.current = true
    setSubmitting(true)
    try {
      const result = await onSubmit(request)
      // After a 401 the app shows the login page; the form keeps its values and messages.
      if (!result.ok && result.loginNeeded) return
      setFieldErrors(result.ok ? {} : result.fieldErrors)
      if (!result.ok) setMessage(formMessage(result))
    } catch {
      setFieldErrors({})
      setMessage(SOMETHING_WENT_WRONG)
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
    <form className="trip" onSubmit={handleSubmit} noValidate>
      <div className="trip-sections">
        <Section title="When" hint="Trips last 1 to 7 days.">
          <div className="row">
            <div className="field">
              <label htmlFor="start_date">Start date</label>
              <input
                id="start_date"
                className="input"
                type="date"
                value={request.start_date}
                aria-invalid={!!fieldErrors.start_date}
                aria-describedby={errorId('start_date')}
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

        <Section title="Budget" hint="What one traveler plans to spend in total.">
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
              For one traveler: entry fees, meals and local transport. Accommodation and shopping
              are not included.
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

        <Section title="Visitor type" hint="Some museums charge foreign visitors and citizens different prices.">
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

        <Section title="What do you like?" hint="Pick at least one. Rotala plans around these.">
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
                </label>
              ))}
            </div>
            <FieldError field="interests" errors={fieldErrors} />
          </fieldset>
        </Section>
      </div>

      <aside className="summary" aria-labelledby="summary-title">
        <div className="summary-card">
          <h2 id="summary-title" className="summary-title">
            Your trip
          </h2>
          <div className="summary-lines">
            <div className="summary-line">
              <CalendarBlankIcon className="summary-icon" size={20} weight="light" aria-hidden="true" />
              <p className="summary-main">{dates ?? 'Istanbul'}</p>
            </div>
            <div className="summary-line">
              <CoinsIcon className="summary-icon" size={20} weight="light" aria-hidden="true" />
              <div>
                <p className="summary-sub">{budget ? formatLira(budget) : 'Add your dates and budget'}</p>
                {budget && days && days >= MIN_DAYS && days <= MAX_DAYS && (
                  <p className="summary-sub">About {formatLira(Math.round(budget / days))} a day</p>
                )}
              </div>
            </div>
          </div>
          {request.interests.length > 0 && (
            <p className="summary-interests">
              {request.interests.length === 1
                ? '1 interest'
                : `${request.interests.length} interests`}
            </p>
          )}

          {message && (
            <p role="alert" className="form-error">
              {message}
            </p>
          )}

          <button type="submit" className="primary" disabled={submitting}>
            {submitting && <span className="spinner" aria-hidden="true" />}
            Plan my trip
          </button>
          <p role="status" className="progress">
            {submitting ? 'Planning your route… This can take up to 30 seconds.' : ''}
          </p>
        </div>
      </aside>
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
    <section className="section">
      <div className="section-head">
        <h2>{title}</h2>
        {hint && <p className="hint">{hint}</p>}
      </div>
      {children}
    </section>
  )
}

/** Fields with a control on the form; their messages are shown next to them. */
const FORM_FIELDS = new Set(Object.keys(EMPTY_REQUEST))

/**
 * The message above the button for a refused request: the answer's own message, else the
 * message of a field the form has no control for (such as the accommodation until WBS-8.2), else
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
  const id = useId()
  return (
    <fieldset className="field" aria-describedby={errors[name] ? `${name}-error` : undefined}>
      <legend className={hideLegend ? 'visually-hidden' : undefined}>{legend}</legend>
      <div className={hints ? 'choices' : 'choices choices-compact'}>
        {options.map((option) => {
          const labelId = `${id}-${option.value}`
          const hint = hints?.[option.value]
          return (
            <label key={option.value} className="choice">
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={value === option.value}
                aria-labelledby={labelId}
                aria-describedby={hint ? `${labelId}-hint` : undefined}
                onChange={() => onChange(option.value)}
              />
              <span id={labelId} className="choice-label">
                {option.label}
              </span>
              {hint && (
                <span id={`${labelId}-hint`} className="choice-hint">
                  {hint}
                </span>
              )}
            </label>
          )
        })}
      </div>
      <FieldError field={name} errors={errors} />
    </fieldset>
  )
}
