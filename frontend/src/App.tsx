import { useCallback, useEffect, useRef, useState } from 'react'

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
import { clearSession, saveSession, useSession, withSession } from '@/auth/session'
import { MyRoutesPage } from '@/routes/MyRoutesPage'
import { RouteView } from '@/routes/RouteView'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

/**
 * The pages share the window's scroll position, so a route opened from the bottom of the form (or
 * of a long list) would show its middle, without the title, the day tabs and the totals.
 */
const scrollToTop = () => window.scrollTo(0, 0)

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'
export const ACCOUNT_DELETED = 'Your account and all your routes have been deleted.'

type View = 'trip' | 'routes' | 'account'

const PAGES: { view: View; label: string }[] = [
  { view: 'trip', label: 'Plan a trip' },
  { view: 'routes', label: 'My routes' },
  { view: 'account', label: 'Account' },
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
 * the route view (UC-03 step 9). Implements FR-13, FR-14, FR-17 and UC-02 A3.
 */
export default function App() {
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
  // The page on the screen, for an answer that arrives up to 30 seconds after its request.
  const shownView = useRef(view)
  useEffect(() => {
    shownView.current = view
  }, [view])
  if (session && session.userId !== formOwner) {
    setFormOwner(session.userId)
    setOpenId(null) // another account's route: the API would answer "Route not found"
  }
  if (session && accountDeleted) setAccountDeleted(false)

  function handleAuthenticated(token: string, expiresIn: number, email: string, mode: AuthMode) {
    const session = saveSession(token, expiresIn, email)
    const returning = mode === 'login' && !!session && session.userId === formOwner
    if (!returning) setView(mode === 'login' ? 'routes' : 'trip')
  }

  function logOut() {
    clearSession()
    setFormOwner(null)
    setView('trip')
    setOpenId(null)
  }

  /**
   * Plans the trip and opens the new draft, or "My routes" when the answer does not name it. A
   * traveler who went to another page while waiting stays there and finds the draft the next time
   * "My routes" opens.
   */
  async function planTrip(request: TripRequest): Promise<SubmitResult> {
    const { result, current } = await withSession((token) => submitTripRequest(request, token))
    if (current && result.ok && shownView.current === 'trip') {
      setOpenId(result.routeId)
      setView('routes')
      scrollToTop()
    }
    return result
  }

  async function deleteMyAccount(password: string): Promise<SubmitResult> {
    const { result, current } = await withSession((token) => deleteAccount(password, token))
    if (current && result.ok) {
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
    <>
      <header className="topbar">
        <a className="wordmark" href="/" aria-label="Rotala home">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <circle cx="7" cy="24" r="3.5" />
            <circle cx="25" cy="8" r="3.5" />
            <path d="M7 20.5V17a6 6 0 0 1 6-6h6a6 6 0 0 0 6-6" />
          </svg>
          rotala
        </a>
        {session && (
          <nav className="topnav" aria-label="Pages">
            {PAGES.map((page) => (
              <button
                key={page.view}
                type="button"
                className="link-button"
                aria-current={view === page.view ? 'page' : undefined}
                onClick={() => {
                  setView(page.view)
                  setOpenId(null)
                }}
              >
                {page.label}
              </button>
            ))}
          </nav>
        )}
      </header>
      {!session && (
        <AuthPage submit={authenticate} onAuthenticated={handleAuthenticated} notice={notice} />
      )}
      {session && view === 'routes' && openId && (
        <RouteView
          key={`${session.userId}:${openId}`}
          load={loadOpenRoute}
          save={saveRoute}
          onBack={() => setOpenId(null)}
        />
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
        />
      )}
      {formOwner && (
        <main className="page" hidden={!session || view !== 'trip'}>
          <div className="intro">
            <h1>Plan your days in Istanbul</h1>
            <p>
              Tell us when you are coming, what you can spend and what you enjoy. Rotala builds a
              day-by-day route from real places, with their opening hours and ticket prices.
            </p>
          </div>
          <TripForm key={formOwner} onSubmit={planTrip} />
        </main>
      )}
    </>
  )
}
