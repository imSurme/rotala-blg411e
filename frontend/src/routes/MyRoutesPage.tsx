import { useCoverFlight } from '@/motion/coverFlight'
import { routeCoverPhoto } from '@/assets/placePhoto'
import { Cover } from '@/components/layout/Destination'
import { usePageTitle } from '@/components/layout/usePageTitle'
import { RoutesSkeleton } from '@/components/ui/Skeleton'
import { DotsThreeIcon, ArrowUpRightIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { MyRoutes, RouteSummary, RoutesResult } from '@/api/savedRoutes'
import { messageText, texts, useTexts } from '@/i18n'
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
 * the card that was changed; one for a route changed or deleted elsewhere offers a reload, which
 * keeps a title that could not be saved. Drafts can also be deleted after confirmation (CR-03).
 * "Open" leads to the route view. Implements FR-60, FR-61, FR-62, FR-63, NFR-31 and US-24.
 */
export function MyRoutesPage({ load, rename, remove, onPlanTrip, onOpen }: MyRoutesPageProps) {
  const t = useTexts()
  usePageTitle(t.common.myRoutes)
  const [list, setList] = useState<ListState>({ status: 'loading' })
  const [pending, setPending] = useState<string>()
  const [generation, setGeneration] = useState(0)
  /** A title that was not saved because its route had changed elsewhere (#212). */
  const [unsaved, setUnsaved] = useState<{ id: string; title: string }>()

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

  /** Loads the list again. A title in `keep` is back in its field afterwards. */
  function reload(keep?: { id: string; title: string }) {
    setUnsaved(keep)
    setList({ status: 'loading' })
    setGeneration((value) => value + 1)
  }

  /** A change that went through shows the list again; a refusal stays with its card. */
  async function settle(route: RouteSummary, change: () => Promise<SubmitResult>) {
    setPending(route.id)
    const result = await change()
    setPending(undefined)
    if (result.ok) reload()
    return result
  }

  return (
    <main className="page routes-page">
      <h1>{t.common.myRoutes}</h1>

      {list.status === 'loading' && (
        <>
          <p role="status" className="hint">
            {t.routes.loading}
          </p>
          <RoutesSkeleton />
        </>
      )}

      {list.status === 'failed' && (
        <div role="alert" className="form-error routes-problem">
          <span>{messageText(list.message)}</span>
          <button type="button" className="inline-link" onClick={() => reload(unsaved)}>
            {t.common.tryAgain}
          </button>
        </div>
      )}

      {list.status === 'ready' &&
        (list.routes.saved.length
          ? (['saved', 'drafts'] as const)
          : (['drafts', 'saved'] as const)
        ).map((group) => {
          const draft = group === 'drafts',
            items = list.routes[group]
          if (draft && !items.length) return null
          return (
            <section className="routes-section" key={group} aria-labelledby={group + '-title'}>
              <h2 id={group + '-title'}>{draft ? t.routes.drafts : t.routes.saved}</h2>
              {draft && <p className="hint">{t.routes.draftsHint}</p>}
              {items.length === 0 ? (
                <div className="routes-empty" data-small={list.routes.drafts.length > 0 || undefined}>
                  <strong>{t.routes.empty}</strong>
                  <p className="hint">
                    {list.routes.drafts.length ? t.routes.emptyWithDrafts : t.routes.emptyHint}
                  </p>
                  <button type="button" className="secondary" onClick={onPlanTrip}>
                    {t.common.planTrip}
                  </button>
                </div>
              ) : (
                <ul className="route-list">
                  {items.map((route, index) => (
                    <SavedRouteCard
                      key={route.id + ':' + route.version}
                      index={draft ? index + 2 : index}
                      draft={draft}
                      locked={pending != null && pending !== route.id}
                      route={route}
                      rename={(title) => settle(route, () => rename(route, title))}
                      remove={() => settle(route, () => remove(route))}
                      unsavedTitle={unsaved?.id === route.id ? unsaved.title : undefined}
                      onDiscard={() => setUnsaved(undefined)}
                      onReload={(title) =>
                        reload(title === undefined ? undefined : { id: route.id, title })
                      }
                      onOpen={() => onOpen(route.id)}
                    />
                  ))}
                </ul>
              )}
            </section>
          )
        })}
    </main>
  )
}

interface SavedRouteCardProps {
  index: number
  draft: boolean
  locked: boolean
  route: RouteSummary
  rename: (title: string) => Promise<SubmitResult>
  remove: () => Promise<SubmitResult>
  /** The title typed before a reload; the card opens with it in the title field. */
  unsavedTitle?: string
  /** The traveler cancelled: `unsavedTitle` is not needed any more. */
  onDiscard: () => void
  /** Loads the list again; `title` is one that could not be saved. */
  onReload: (title?: string) => void
  onOpen: () => void
}

/** A refusal shown in its card; a route changed or deleted elsewhere offers a reload (FR-63). */
interface Problem {
  message: string
  reload: boolean
  /** The title that was refused, if the change was a new title. */
  title?: string
}

type Mode = 'view' | 'renaming' | 'confirming'

/**
 * A saved route with "Rename" and "Delete"; each opens its own small form inside the card. The
 * focus moves into the form (the title field, or Cancel of the confirmation) and back to the
 * button that opened it when the form closes without a change, so keyboard and screen reader
 * users stay at the card (NFR-20).
 */
function SavedRouteCard({
  index,
  draft,
  locked,
  route,
  rename,
  remove,
  unsavedTitle,
  onDiscard,
  onReload,
  onOpen,
}: SavedRouteCardProps) {
  const t = useTexts()
  const takeOff = useCoverFlight()
  const title = draft ? t.common.draft : (route.title ?? t.routes.savedRoute)
  const [expanded, toggle] = useState(false)
  const more = useRef<HTMLButtonElement>(null)
  const [mode, setMode] = useState<Mode>(unsavedTitle === undefined ? 'view' : 'renaming')
  const [draftTitle, setDraftTitle] = useState(unsavedTitle ?? title)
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
  function close(discard = true) {
    toggle(true)
    returnTo.current = mode === 'renaming' ? 'rename' : 'delete'
    setMode('view')
    if (discard) {
      setDraftTitle(title)
      onDiscard()
    }
    setTitleError(undefined)
  }

  async function run(change: () => Promise<SubmitResult>, newTitle?: string) {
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
        title: newTitle,
      })
    }
    close(false)
  }

  function submitTitle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (locked || busy || !draftTitle.trim()) return
    const newTitle = draftTitle.trim()
    void run(() => rename(newTitle), newTitle)
  }

  return (
    <li className="route-card" aria-label={title}>
      <Cover index={index} routeId={route.id} photo={routeCoverPhoto(route.cover_places)} />
      <RouteHeading title={title} route={route} />

      {problem && (
        <div role="alert" className="form-error routes-problem">
          <span>{messageText(problem.message)}</span>
          {problem.reload && (
            <button
              type="button"
              className="inline-link"
              disabled={locked}
              onClick={() => onReload(problem.title)}
            >
              {t.common.reload}
            </button>
          )}
        </div>
      )}

      {mode === 'view' && (
        <div className="route-actions">
          <button
            type="button"
            className="inline-link open-route"
            disabled={locked}
            onClick={(e) => {
              takeOff(
                e.currentTarget.closest('.route-card')?.querySelector<HTMLImageElement>('.cover') ??
                  null,
                route.id,
                true,
              )
              onOpen()
            }}
          >
            {t.routes.open} <ArrowUpRightIcon aria-hidden="true" />
          </button>
          <div
            className="card-menu"
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) toggle(false)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                toggle(false)
                more.current?.focus()
              }
            }}
          >
            <button
              type="button"
              aria-expanded={expanded}
              disabled={locked}
              className="round glass"
              aria-label={t.routes.actions}
              ref={more}
              onClick={() => toggle(!expanded)}
            >
              <DotsThreeIcon weight="bold" />
            </button>
            {expanded && (
              <div className="options">
                {!draft && (
                  <button
                    disabled={locked}
                    ref={renameButton}
                    type="button"
                    className="chip-button"
                    onClick={() => open('renaming')}
                  >
                    {t.routes.rename}
                  </button>
                )}
                <button
                  disabled={locked}
                  ref={deleteButton}
                  type="button"
                  className="chip-button chip-danger"
                  onClick={() => open('confirming')}
                >
                  {t.routes.delete}
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {mode === 'renaming' && (
        <form className="route-rename" onSubmit={submitTitle} noValidate>
          <label htmlFor={`title-${route.id}`} className="visually-hidden">
            {t.common.title}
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
              {messageText(titleError)}
            </p>
          )}
          <div className="route-actions">
            <button
              type="submit"
              className="chip-button chip-primary"
              disabled={locked || busy || draftTitle.trim() === ''}
            >
              {t.common.save}
            </button>
            <button
              type="button"
              className="chip-button"
              onClick={() => close()}
              disabled={locked || busy}
            >
              {t.common.cancel}
            </button>
          </div>
        </form>
      )}

      {mode === 'confirming' && (
        <div className="route-confirm">
          <p>{t.routes.confirmDelete(title)}</p>
          <div className="route-actions">
            <button
              type="button"
              className="chip-button chip-danger-solid"
              disabled={locked || busy}
              onClick={() => void run(remove)}
            >
              {t.routes.deleteRoute}
            </button>
            <button
              ref={keepButton}
              type="button"
              className="chip-button"
              onClick={() => close()}
              disabled={locked || busy}
            >
              {t.common.cancel}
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

/** "today", "24 Nov", or "30 Dec 2025" for another year; saved routes never expire (FR-64). */
function changedOn(updatedAt: string, now = new Date()): string {
  const changed = new Date(updatedAt)
  const [day, today] = [dayKey.format(changed), dayKey.format(now)]
  const t = texts()
  if (day === today) return t.routes.today
  return changed.toLocaleDateString(t.locale, {
    timeZone: TIME_ZONE,
    day: 'numeric',
    month: 'short',
    year: day.slice(0, 4) === today.slice(0, 4) ? undefined : 'numeric',
  })
}

/** The title, the dates with the number of days, and when the route last changed (FR-60). */
function RouteHeading({ title, route }: { title: string; route: RouteSummary }) {
  const t = useTexts()
  const days = t.common.days(route.day_count)
  const dates = dateRange(route.start_date, route.day_count)
  return (
    <div className="route-heading">
      <h3>{title}</h3>
      <p className="hint">{dates ? `${dates} · ${days}` : days}</p>
      <p className="hint">{t.routes.changed(changedOn(route.updated_at))}</p>
    </div>
  )
}
