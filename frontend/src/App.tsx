import { FlightContext, type Flight } from '@/motion/coverFlight'
import { GlassLens } from '@/components/ui/glass'
import { PathIcon, MapTrifoldIcon, CompassIcon, UserCircleIcon } from '@phosphor-icons/react'
import { lazy, Suspense, useCallback, useState, useEffect, useLayoutEffect, useRef } from 'react'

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
import { clearSession, currentSession, saveSession, useSession, withSession } from '@/auth/session'
import { MyRoutesPage } from '@/routes/MyRoutesPage'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

const RouteView = lazy(() => import('@/routes/RouteView').then((m) => ({ default: m.RouteView })))

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'
export const ACCOUNT_DELETED = 'Your account and all your routes have been deleted.'

type View = 'trip' | 'routes' | 'account'

const PAGES: { view: View; label: string; icon: typeof CompassIcon }[] = [
  { view: 'trip', label: 'Plan a trip', icon: CompassIcon },
  { view: 'routes', label: 'My routes', icon: MapTrifoldIcon },
  { view: 'account', label: 'Account', icon: UserCircleIcon },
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
 * (NFR-15). "My routes" and the account page are remounted for each account. A planned trip
 * opens its new draft in the route view. A request is answered for the session that sent it
 * (`withSession`). Implements FR-13, FR-14, FR-17, FR-27 and UC-02 A3.
 */
export default function App() {
  const flight = useRef<Flight | null>(null)
  const session = useSession()
  const [view, setView] = useState<View>('trip')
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
    if (document.documentElement.scrollTop) document.documentElement.scrollTop = 0
  }, [view, openId, session?.userId])
  useEffect(() => {
    function signedOut(event: StorageEvent) {
      if (
        (event.key === 'rotala.session' || event.key === null) &&
        event.oldValue &&
        event.newValue === null &&
        !currentSession()
      ) {
        setFormOwner(null)
        setView('trip')
        setOpenId(null)
      }
    }
    window.addEventListener('storage', signedOut)
    return () => window.removeEventListener('storage', signedOut)
  }, [])
  if (session && session.userId !== formOwner) {
    setFormOwner(session.userId)
    setOpenId(null)
  }
  if (session && accountDeleted) setAccountDeleted(false)

  function handleAuthenticated(token: string, expiresIn: number, email: string, mode: AuthMode) {
    const session = saveSession(token, expiresIn, email)
    const returning = mode === 'login' && !!session && session.userId === formOwner
    if (!returning) setView(mode === 'login' ? 'routes' : 'trip')
  }

  /** Opens the new draft in the route view (FR-27), or My routes, where it is listed. */
  async function planTrip(request: TripRequest): Promise<SubmitResult & { open?: () => void }> {
    const sender = currentSession()
    if (!formOwner || currentSession()?.userId !== formOwner)
      return { ok: false, loginNeeded: true, fieldErrors: {} }
    const { result, current } = await withSession((token) => submitTripRequest(request, token))
    if (current && result.ok && shown.current === 'trip') {
      return {
        ...result,
        open: () => {
          if (currentSession() !== sender || shown.current !== 'trip') return
          setOpenId(result.routeId ?? null)
          setView('routes')
        },
      }
    }
    return result
  }

  function logOut() {
    flight.current = null
    clearSession()
    setFormOwner(null)
    setView('trip')
    setOpenId(null)
  }

  async function deleteMyAccount(password: string): Promise<SubmitResult> {
    const { result, current } = await withSession((token) => deleteAccount(password, token))
    if ((current || !currentSession()) && result.ok) {
      setFormOwner(null)
      setView('trip')
      setOpenId(null)
      setAccountDeleted(true)
      clearSession()
    }
    return result
  }

  const notice = accountDeleted ? ACCOUNT_DELETED : formOwner ? SESSION_ENDED : undefined

  return (
    <FlightContext.Provider value={flight}>
      <header className="topbar">
        <a
          className="wordmark"
          href="/"
          aria-label="Rotala home"
          onClick={(e) => {
            e.preventDefault()
            setView('trip')
            setOpenId(null)
            document.documentElement.scrollTop = 0
          }}
        >
          <PathIcon size={32} weight="bold" aria-hidden="true" />
          rotala
        </a>
        {session && (
          <nav data-glass-host="" className="topnav liquid-track" aria-label="Pages">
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
                <span>{page.label}</span>
              </button>
            ))}
          </nav>
        )}
      </header>
      {!session && (
        <AuthPage submit={authenticate} onAuthenticated={handleAuthenticated} notice={notice} />
      )}
      {session && view === 'routes' && openId && (
        <Suspense
          fallback={
            <p className="page" role="status">
              Loading the route…
            </p>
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
          onOpen={setOpenId}
        />
      )}
      {session && view === 'account' && (
        <AccountPage
          key={session.userId}
          email={session.email}
          submitDeletion={deleteMyAccount}
          onLogOut={logOut}
        />
      )}
      {formOwner && (
        <main className="page planner" hidden={!session || view !== 'trip'}>
          <TripForm key={formOwner} onSubmit={planTrip} />
        </main>
      )}
    </FlightContext.Provider>
  )
}
