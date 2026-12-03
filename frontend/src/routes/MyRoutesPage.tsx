import { WarningCircleIcon } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'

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

/** A refusal the page shows above the lists; a change made elsewhere offers a reload (FR-63). */
interface Problem {
  message: string
  reload: boolean
}

/**
 * UI-07 "My routes": the traveler's saved routes and drafts, each most recently changed first,
 * with the start date, the number of days and the last change; drafts carry the 7-day note. A
 * saved route can be renamed, or deleted after a confirmation; a change based on an outdated
 * version gets the API's message and a reload. Drafts are not renamed or deleted here (FR-62
 * names saved routes, Q-65). "Open" leads to the route view. Implements FR-60, FR-61, FR-62,
 * FR-63 and US-24.
 */
export function MyRoutesPage({ load, rename, remove, onPlanTrip, onOpen }: MyRoutesPageProps) {
  const [list, setList] = useState<ListState>({ status: 'loading' })
  const [problem, setProblem] = useState<Problem>()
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
    setProblem(undefined)
    setList({ status: 'loading' })
    setGeneration((value) => value + 1)
  }

  /** Applies the answer to a change: the list again on success, else the refusal. */
  function settle(result: SubmitResult): SubmitResult {
    if (result.ok) reload()
    else if (!result.loginNeeded && result.message) {
      setProblem({ message: result.message, reload: !!result.conflict })
    }
    return result
  }

  return (
    <main className="page routes-page">
      <h1>My routes</h1>

      {problem && (
        <div role="alert" className="form-error routes-problem">
          <span>{problem.message}</span>
          {problem.reload && (
            <button type="button" className="inline-link" onClick={reload}>
              Reload
            </button>
          )}
        </div>
      )}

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
  onOpen: () => void
}

/** A saved route with "Rename" and "Delete"; each opens its own small form inside the card. */
function SavedRouteCard({ route, rename, remove, onOpen }: SavedRouteCardProps) {
  const title = route.title ?? 'Saved route'
  const [mode, setMode] = useState<'view' | 'renaming' | 'confirming'>('view')
  const [draftTitle, setDraftTitle] = useState(title)
  const [titleError, setTitleError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function run(change: () => Promise<SubmitResult>) {
    setBusy(true)
    const result = await change()
    setBusy(false)
    if (!result.ok && result.fieldErrors.title) setTitleError(result.fieldErrors.title)
    else if (!result.ok) setMode('view')
  }

  function submitTitle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(() => rename(draftTitle.trim()))
  }

  function cancel() {
    setMode('view')
    setDraftTitle(title)
    setTitleError(undefined)
  }

  return (
    <li className="route-card" aria-label={title}>
      <RouteHeading title={title} route={route} />

      {mode === 'view' && (
        <div className="route-actions">
          <button type="button" className="chip-button chip-primary" onClick={onOpen}>
            Open
          </button>
          <button type="button" className="chip-button" onClick={() => setMode('renaming')}>
            Rename
          </button>
          <button
            type="button"
            className="chip-button chip-danger"
            onClick={() => setMode('confirming')}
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
            <button type="button" className="chip-button" onClick={cancel} disabled={busy}>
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
            <button type="button" className="chip-button" onClick={cancel} disabled={busy}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

const changedFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' })

/** The title, the dates with the number of days, and when the route last changed (FR-60). */
function RouteHeading({ title, route }: { title: string; route: RouteSummary }) {
  const days = `${route.day_count} ${route.day_count === 1 ? 'day' : 'days'}`
  const dates = dateRange(route.start_date, route.day_count)
  const changed = new Date(route.updated_at)
  const today = new Date().toDateString() === changed.toDateString()
  return (
    <div className="route-heading">
      <h3>{title}</h3>
      <p className="hint">{dates ? `${dates} · ${days}` : days}</p>
      <p className="hint">Changed {today ? 'today' : changedFormat.format(changed)}</p>
    </div>
  )
}
