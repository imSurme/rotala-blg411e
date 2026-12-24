import { FlightContext, type Flight } from '@/motion/coverFlight'
import { GlassLens } from '@/components/ui/glass'
import { PathIcon, MapTrifoldIcon, CompassIcon, UserCircleIcon } from '@phosphor-icons/react'
import { lazy, Suspense, useCallback, useState, useEffect, useLayoutEffect, useRef } from 'react'

import { AccountSections } from '@/account/AccountSections'
import { usePreferences } from '@/account/usePreferences'
import { deleteAccount } from '@/api/account'
import { logIn, register } from '@/api/auth'
import {
  deleteRoute,
  listRoutes,
  openRoute,
  renameRoute,
  saveDraft,
  type RouteSummary,
  type StoredRoute,
} from '@/api/savedRoutes'
import { submitTripRequest } from '@/api/trips'
import { AccountPage } from '@/auth/AccountPage'
import { AuthPage, type AuthMode } from '@/auth/AuthPage'
import {
  currentSession,
  logOutEverywhere,
  logOutOf,
  onLogOutElsewhere,
  refreshSession,
  saveSession,
  useSession,
  withSession,
} from '@/auth/session'
import { LanguageSwitch } from '@/components/layout/LanguageSwitch'
import { usePageTitle } from '@/components/layout/usePageTitle'
import { RouteSkeleton } from '@/components/ui/Skeleton'
import { useTexts } from '@/i18n'
import { en } from '@/i18n/en'
import { MyRoutesPage } from '@/routes/MyRoutesPage'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripPlace, TripRequest } from '@/trip/types'
import { usePageHistory } from '@/usePageHistory'

const RouteView = lazy(() => import('@/routes/RouteView').then((m) => ({ default: m.RouteView })))
/**
 * The pages share the window's scroll position, so a route opened from the bottom of the form (or
 * of a long list) would show its middle, without the title, the day tabs and the totals.
 */
const scrollToTop = () => window.scrollTo(0, 0)

export const SESSION_ENDED = en.messages.sessionEnded
export const ACCOUNT_DELETED = en.messages.accountDeleted

const VIEWS = ['trip', 'routes', 'account'] as const
type View = (typeof VIEWS)[number]

const PAGES: {
  view: View
  label: 'planTrip' | 'myRoutes' | 'account'
  icon: typeof CompassIcon
}[] = [
  { view: 'trip', label: 'planTrip', icon: CompassIcon },
  { view: 'routes', label: 'myRoutes', icon: MapTrifoldIcon },
  { view: 'account', label: 'account', icon: UserCircleIcon },
]

const authenticate = (mode: AuthMode, email: string, password: string) =>
  mode === 'login' ? logIn(email, password) : register(email, password)

// Requests sent as the current session; a 401 ends that session only (withSession).
const loadRoutes = async () => (await withSession(listRoutes)).result
const renameSaved = async (route: RouteSummary, title: string) =>
  (await withSession((token) => renameRoute(route, title, token))).result
const deleteSaved = async (route: RouteSummary) =>
  (await withSession((token) => deleteRoute(route, token))).result
const saveRoute = async (route: StoredRoute, title: string) =>
  (await withSession((token) => saveDraft(route, title, token))).result

/**
 * The app shell: the login page while there is no session, then the trip form, "My routes"
 * (UI-07) or the account page (UI-08), chosen in the header.
 *
 * The page follows the browser's one session (`useSession`), so a login or log out in another
 * tab shows here at once. A registration opens the trip form (UC-01) and a login "My routes"
 * (UC-02), except that the same account logging in again after its session ended returns to the
 * page that was open (UC-02 A3). The
 * trip form belongs to the account that opened it: it comes back only if the same account logs
 * in again; any other account gets a fresh form, so a traveler never sees another one's trip
 * (NFR-15). "My routes" and the account page are remounted for each account. A request is
 * answered for the session that sent it (`withSession`). A planned trip opens as the new draft in
 * the route view (UC-03 step 9). The browser's Back and Forward move between the pages
 * (`usePageHistory`). Implements FR-13, FR-14, FR-17 and UC-02 A3.
 */
export default function App() {
  const t = useTexts()
  const flight = useRef<Flight | null>(null)
  const session = useSession()
  const [view, setView] = useState<View>('trip')
  const [preferences, setPreferences] = usePreferences(session?.userId ?? null)
  const [tripPlaces, setTripPlaces] = useState<TripPlace[]>([])
  const [formOwner, setFormOwner] = useState<string | null>(session?.userId ?? null)
  const [accountDeleted, setAccountDeleted] = useState(false)
  // The route open in the route view, inside "My routes".
  const [openId, setOpenId] = useState<string | null>(null)
  const loadOpenRoute = useCallback(
    async () => (await withSession((token) => openRoute(openId ?? '', token))).result,
    [openId],
  )
  const shown = useRef(view)
  useLayoutEffect(() => {
    shown.current = view
    // Before the browser paints the new page; a page already at its top is left alone.
    if (document.documentElement.scrollTop) scrollToTop()
  }, [view, openId, session?.userId])
  const owner = useRef(formOwner)
  useLayoutEffect(() => {
    owner.current = formOwner
  }, [formOwner])
  const forget = useCallback(() => {
    setFormOwner(null)
    setTripPlaces([])
    setView('trip')
    setOpenId(null)
  }, [])
  // A log out in another tab drops the form here too; an ended session keeps it (UC-02 A3).
  useEffect(
    () => onLogOutElsewhere((userId) => void (userId === owner.current && forget())),
    [forget],
  )
  if (session && session.userId !== formOwner) {
    setFormOwner(session.userId)
    setTripPlaces([]) // another account's places are never shown (NFR-15)
    setOpenId(null)
  }
  if (session && accountDeleted) setAccountDeleted(false)
  const move = useCallback((view: View, openId: string | null) => {
    flight.current = null
    setView(view)
    setOpenId(openId)
  }, [])
  usePageHistory({ views: VIEWS, owner: session?.userId ?? null, view, openId, onMove: move })

  function handleAuthenticated(token: string, expiresIn: number, email: string, mode: AuthMode) {
    // Another tab logged in while this answer was on its way: its login stays, and the page,
    // which may not have had the event yet, follows it (NFR-15).
    if (currentSession()) return refreshSession()
    const session = saveSession(token, expiresIn, email)
    const returning = mode === 'login' && !!session && session.userId === formOwner
    if (!returning) setView(mode === 'login' ? 'routes' : 'trip')
  }

  /**
   * Whether the browser's session is the one this page shows. Another tab may have logged in as
   * somebody else before this tab got the event: then nothing is sent, and the page follows.
   * Implements NFR-15.
   */
  function ownsSession(): boolean {
    if (formOwner && currentSession()?.userId === formOwner) return true
    refreshSession()
    return false
  }

  /** Opens the new draft in the route view (FR-27), or My routes, where it is listed. */
  async function planTrip(request: TripRequest): Promise<SubmitResult & { open?: () => void }> {
    if (!ownsSession()) return { ok: false, loginNeeded: true, fieldErrors: {} }
    const sender = currentSession()
    const { result, current } = await withSession((token) => submitTripRequest(request, token))
    if (current && result.ok) setTripPlaces([]) // the new route has them
    if (current && result.ok && shown.current === 'trip') {
      return {
        ...result,
        open: () => {
          if (currentSession()?.userId !== sender?.userId || shown.current !== 'trip') return
          setOpenId(result.routeId)
          scrollToTop()
          setView('routes')
        },
      }
    }
    return result
  }

  /** Logs out the account the page shows, never a newer login of another tab (FR-13). */
  function logOut() {
    if (!session || !logOutOf(session)) return
    flight.current = null
    forget()
  }

  async function deleteMyAccount(password: string): Promise<SubmitResult> {
    if (!ownsSession()) return { ok: false, loginNeeded: true, fieldErrors: {} }
    const deleted = formOwner
    const { result } = await withSession((token) => deleteAccount(password, token))
    // The answer is about the account that asked, whoever uses the page by now.
    if (result.ok && owner.current === deleted) {
      forget()
      setAccountDeleted(true)
      if (currentSession()?.userId === deleted) logOutEverywhere()
    }
    return result
  }

  // The other pages, which are not kept while hidden, name themselves.
  usePageTitle(
    !session || view === 'routes'
      ? undefined
      : t.common[view === 'trip' ? 'planTrip' : 'account'],
  )
  const notice = accountDeleted ? ACCOUNT_DELETED : formOwner ? SESSION_ENDED : undefined

  return (
    <FlightContext.Provider value={flight}>
      <header className="topbar">
        <a
          className="wordmark"
          href="/"
          aria-label={t.app.home}
          onClick={(e) => {
            e.preventDefault()
            setView('trip')
            setOpenId(null)
            scrollToTop()
          }}
        >
          <PathIcon size={32} weight="bold" aria-hidden="true" />
          rotala
        </a>
        {session && (
          <nav data-glass-host="" className="topnav liquid-track" aria-label={t.app.pages}>
            <GlassLens value={view} />
            {PAGES.map((page) => (
              <button
                key={page.view}
                type="button"
                data-glass-option=""
                className="link-button"
                aria-current={view === page.view ? 'page' : undefined}
                onClick={() => {
                  flight.current = null
                  setView(page.view)
                  setOpenId(null)
                }}
              >
                {view === page.view && <span aria-hidden="true" data-glass-highlight="" />}
                <page.icon size={19} aria-hidden="true" />
                <span>{t.common[page.label]}</span>
              </button>
            ))}
          </nav>
        )}
        <LanguageSwitch />
      </header>
      {!session && (
        <AuthPage submit={authenticate} onAuthenticated={handleAuthenticated} notice={notice} />
      )}
      {session && view === 'routes' && openId && (
        <Suspense
          fallback={
            <main className="page route-page">
              <p role="status" className="hint">
                {t.common.loadingRoute}
              </p>
              <RouteSkeleton />
            </main>
          }
        >
          <RouteView
            key={`${session.userId}:${openId}`}
            load={loadOpenRoute}
            save={saveRoute}
            onBack={() => setOpenId(null)}
          />
        </Suspense>
      )}
      {session && view === 'routes' && !openId && (
        <MyRoutesPage
          key={session.userId}
          load={loadRoutes}
          rename={renameSaved}
          remove={deleteSaved}
          onPlanTrip={() => setView('trip')}
          onOpen={(id) => {
            setOpenId(id)
            scrollToTop()
          }}
        />
      )}
      {session && view === 'account' && (
        <AccountPage
          key={session.userId}
          email={session.email}
          submitDeletion={deleteMyAccount}
          onLogOut={logOut}
        >
          <AccountSections
            owner={session.userId}
            onOpenRoute={(id) => {
              setOpenId(id)
              setView('routes')
            }}
            onPlanTrip={() => setView('trip')}
            onPreferences={setPreferences}
            tripPlaces={tripPlaces}
            onTripPlaces={setTripPlaces}
          />
        </AccountPage>
      )}
      {formOwner && (
        <main className="page planner" hidden={!session || view !== 'trip'}>
          <TripForm
            key={formOwner}
            defaults={preferences}
            places={tripPlaces}
            onPlaces={setTripPlaces}
            onSubmit={planTrip}
            shown={!!session && view === 'trip'}
          />
        </main>
      )}
    </FlightContext.Provider>
  )
}
