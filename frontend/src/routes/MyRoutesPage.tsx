import { WarningCircleIcon } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { MyRoutes, RouteSummary, RoutesResult } from '@/api/savedRoutes'
import { dateRange } from '@/trip/summary'
import type { SubmitResult } from '@/trip/types'

interface MyRoutesPageProps {
  load: () => Promise<RoutesResult>
  rename: (route: RouteSummary, title: string) => Promise<SubmitResult>
  remove: (route: RouteSummary) => Promise<SubmitResult>
  onPlanTrip: () => void
  /** Opens a route in the route view (UC-04). */
  onOpen: (id: string) => void
}

type ListState =
  | { status: 'loading' }
  | { status: 'failed'; message: string }
  | { status: 'ready'; routes: MyRoutes }

/**
 * UI-07 "My routes": the traveler's saved routes and drafts, each most recently changed first,
 * with the start date, the number of days and the last change in Istanbul time; drafts carry the
 * 7-day note. A saved route can be renamed, or deleted after a confirmation. A refusal shows in
 * the card that was changed; one for a route changed or deleted elsewhere offers a reload. Drafts
 * are not renamed or deleted here (FR-62 names saved routes, Q-65). "Open" leads to the route
 * view. Implements FR-60, FR-61, FR-62, FR-63, NFR-31 and US-24.
 */
export function MyRoutesPage({ load, rename, remove, onPlanTrip, onOpen }: MyRoutesPageProps) {
  const [list, setList] = useState<ListState>({ status: 'loading' })
  const [generation, setGeneration] = useState(0)

  useEffect(() => {
    let current = true
    load().then((result) => {
      if (!current) return
      if (result.ok) setList({ status: 'ready', routes: result.routes })
      else if (!result.loginNeeded) {
        setList({ status: 'failed', message: result.message ?? SOMETHING_WENT_WRONG })
      }
    })
    return () => {
      current = false
    }
  }, [load, generation])

  function reload() {
    setList({ status: 'loading' })
    setGeneration((value) => value + 1)
  }

  /** A change that went through shows the list again; a refusal stays with its card. */
  function settle(result: SubmitResult): SubmitResult {
    if (result.ok) reload()
    return result
  }

  return (
    <main className="page routes-page">
      <h1>My routes</h1>

      {list.status === 'loading' && (
        <p role="status" className="hint">
          Loading your routes…
        </p>
      )}

      {list.status === 'failed' && (
        <div role="alert" className="form-error routes-problem">
          <span>{list.message}</span>
          <button type="button" className="inline-link" onClick={reload}>
            Try again
          </button>
        </div>
      )}

      {list.status === 'ready' && (
        <>
          <section className="routes-section" aria-labelledby="saved-title">
            <h2 id="saved-title">Saved routes</h2>
            {list.routes.saved.length === 0 ? (
              <div className="routes-empty">
                <p>No saved routes yet.</p>
                <button type="button" className="secondary" onClick={onPlanTrip}>
                  Plan a trip
                </button>
              </div>
            ) : (
              <ul className="route-list">
                {list.routes.saved.map((route) => (
                  <SavedRouteCard
                    key={`${route.id}:${route.version}`}
                    route={route}
                    rename={async (title) => settle(await rename(route, title))}
                    remove={async () => settle(await remove(route))}
                    onReload={reload}
                    onOpen={() => onOpen(route.id)}
                  />
                ))}
              </ul>
            )}
          </section>

          {list.routes.drafts.length > 0 && (
            <section className="routes-section" aria-labelledby="drafts-title">
              <h2 id="drafts-title">Drafts</h2>
              <p className="hint">Drafts are deleted after 7 days without changes.</p>
              <ul className="route-list">
                {list.routes.drafts.map((route) => (
                  <li key={route.id} className="route-card" aria-label="Draft">
                    <RouteHeading title="Draft" route={route} />
                    <div className="route-actions">
                      <button
                        type="button"
                        className="chip-button chip-primary"
                        onClick={() => onOpen(route.id)}
                      >
                        Open
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </main>
  )
}

interface SavedRouteCardProps {
  route: RouteSummary
  rename: (title: string) => Promise<SubmitResult>
  remove: () => Promise<SubmitResult>
  onReload: () => void
  onOpen: () => void
}

/** A refusal shown in its card; a route changed or deleted elsewhere offers a reload (FR-63). */
interface Problem {
  message: string
  reload: boolean
}

type Mode = 'view' | 'renaming' | 'confirming'

/**
 * A saved route with "Rename" and "Delete"; each opens its own small form inside the card. The
 * focus moves into the form (the title field, or Cancel of the confirmation) and back to the
 * button that opened it when the form closes without a change, so keyboard and screen reader
 * users stay at the card (NFR-20).
 */
function SavedRouteCard({ route, rename, remove, onReload, onOpen }: SavedRouteCardProps) {
  const title = route.title ?? 'Saved route'
  const [mode, setMode] = useState<Mode>('view')
  const [draftTitle, setDraftTitle] = useState(title)
  const [titleError, setTitleError] = useState<string>()
  const [problem, setProblem] = useState<Problem>()
  const [busy, setBusy] = useState(false)
  const renameButton = useRef<HTMLButtonElement>(null)
  const deleteButton = useRef<HTMLButtonElement>(null)
  const keepButton = useRef<HTMLButtonElement>(null)
  // The button to focus once the actions are shown again; it is not mounted while a form is open.
  const returnTo = useRef<'rename' | 'delete' | null>(null)

  useEffect(() => {
    if (mode === 'confirming') keepButton.current?.focus()
    if (mode === 'view' && returnTo.current) {
      ;(returnTo.current === 'rename' ? renameButton : deleteButton).current?.focus()
      returnTo.current = null
    }
  }, [mode])

  function open(next: Mode) {
    setProblem(undefined)
    setMode(next)
  }

  /** Closes the form and puts the focus back on the button that opened it. */
  function close() {
    returnTo.current = mode === 'renaming' ? 'rename' : 'delete'
    setMode('view')
    setDraftTitle(title)
    setTitleError(undefined)
  }

  async function run(change: () => Promise<SubmitResult>) {
    setBusy(true)
    const result = await change()
    setBusy(false)
    if (result.ok) return
    if (result.fieldErrors.title) {
      setTitleError(result.fieldErrors.title)
      return
    }
    if (!result.loginNeeded) {
      setProblem({
        message: result.message ?? SOMETHING_WENT_WRONG,
        reload: !!(result.conflict || result.notFound),
      })
    }
    close()
  }

  function submitTitle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(() => rename(draftTitle.trim()))
  }

  return (
    <li className="route-card" aria-label={title}>
      <RouteHeading title={title} route={route} />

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

      {mode === 'view' && (
        <div className="route-actions">
          <button type="button" className="chip-button chip-primary" onClick={onOpen}>
            Open
          </button>
          <button
            ref={renameButton}
            type="button"
            className="chip-button"
            onClick={() => open('renaming')}
          >
            Rename
          </button>
          <button
            ref={deleteButton}
            type="button"
            className="chip-button chip-danger"
            onClick={() => open('confirming')}
          >
            Delete
          </button>
        </div>
      )}

      {mode === 'renaming' && (
        <form className="route-rename" onSubmit={submitTitle} noValidate>
          <label htmlFor={`title-${route.id}`} className="visually-hidden">
            Title
          </label>
          <input
            id={`title-${route.id}`}
            className="input"
            value={draftTitle}
            maxLength={200}
            autoFocus
            aria-invalid={!!titleError}
            aria-describedby={titleError ? `title-${route.id}-error` : undefined}
            onChange={(e) => setDraftTitle(e.target.value)}
          />
          {titleError && (
            <p id={`title-${route.id}-error`} className="field-error">
              <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
              {titleError}
            </p>
          )}
          <div className="route-actions">
            <button
              type="submit"
              className="chip-button chip-primary"
              disabled={busy || draftTitle.trim() === ''}
            >
              Save
            </button>
            <button type="button" className="chip-button" onClick={close} disabled={busy}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {mode === 'confirming' && (
        <div className="route-confirm">
          <p>Delete "{title}"? This cannot be undone.</p>
          <div className="route-actions">
            <button
              type="button"
              className="chip-button chip-danger-solid"
              disabled={busy}
              onClick={() => void run(remove)}
            >
              Delete route
            </button>
            <button
              ref={keepButton}
              type="button"
              className="chip-button"
              onClick={close}
              disabled={busy}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

/** Days and times are Istanbul's, whatever the device's time zone (NFR-31). */
const TIME_ZONE = 'Europe/Istanbul'
const dayKey = new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE, dateStyle: 'short' })
const dayMonth = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIME_ZONE,
  day: 'numeric',
  month: 'short',
})
const dayMonthYear = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIME_ZONE,
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})

/** "today", "24 Nov", or "30 Dec 2025" for another year; saved routes never expire (FR-64). */
function changedOn(updatedAt: string, now = new Date()): string {
  const changed = new Date(updatedAt)
  const [day, today] = [dayKey.format(changed), dayKey.format(now)]
  if (day === today) return 'today'
  return (day.slice(0, 4) === today.slice(0, 4) ? dayMonth : dayMonthYear).format(changed)
}

/** The title, the dates with the number of days, and when the route last changed (FR-60). */
function RouteHeading({ title, route }: { title: string; route: RouteSummary }) {
  const days = `${route.day_count} ${route.day_count === 1 ? 'day' : 'days'}`
  const dates = dateRange(route.start_date, route.day_count)
  return (
    <div className="route-heading">
      <h3>{title}</h3>
      <p className="hint">{dates ? `${dates} · ${days}` : days}</p>
      <p className="hint">Changed {changedOn(route.updated_at)}</p>
    </div>
  )
}
