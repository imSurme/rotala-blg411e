import { useState } from 'react'

import { deleteAccount } from '@/api/account'
import { logIn, register } from '@/api/auth'
import { submitTripRequest } from '@/api/trips'
import { AccountPage } from '@/auth/AccountPage'
import { AuthPage, type AuthMode } from '@/auth/AuthPage'
import { clearSession, currentSession, endSessionOf, saveSession, useSession } from '@/auth/session'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'
export const ACCOUNT_DELETED = 'Your account and all your routes have been deleted.'

const authenticate = (mode: AuthMode, email: string, password: string) =>
  mode === 'login' ? logIn(email, password) : register(email, password)

/**
 * The app shell: the login page while there is no session, then the trip form or the account
 * page (UI-08).
 *
 * The page follows the browser's one session (`useSession`), so a login or log out in another
 * tab shows here at once. The trip form belongs to the account that opened it: when the session
 * ends, the form waits hidden and comes back only if the same account logs in again; any other
 * account gets a fresh form, so a traveler never sees another one's trip (NFR-15). The account
 * page is remounted for each account, so it never shows one address while it deletes another.
 * A request is answered for the session that sent it: its 401 or its deletion ends that session
 * only, never a newer login. Implements FR-13, FR-14, FR-17 and UC-02 A3.
 */
export default function App() {
  const session = useSession()
  const [view, setView] = useState<'trip' | 'account'>('trip')
  const [formOwner, setFormOwner] = useState<string | null>(session?.userId ?? null)
  const [accountDeleted, setAccountDeleted] = useState(false)
  if (session && session.userId !== formOwner) setFormOwner(session.userId)
  if (session && accountDeleted) setAccountDeleted(false)

  function logOut() {
    clearSession()
    setFormOwner(null)
    setView('trip')
  }

  async function planTrip(request: TripRequest): Promise<SubmitResult> {
    const sender = currentSession()
    const result = await submitTripRequest(request, sender?.token ?? null)
    if (!result.ok && result.loginNeeded && sender) endSessionOf(sender)
    return result
  }

  async function deleteMyAccount(password: string): Promise<SubmitResult> {
    const sender = currentSession()
    const result = await deleteAccount(password, sender?.token ?? null)
    // Another login took over meanwhile: this answer is not about the session on the page.
    if (!sender || currentSession()?.token !== sender.token) return result
    if (result.ok) {
      setFormOwner(null)
      setView('trip')
      setAccountDeleted(true)
      endSessionOf(sender)
    } else if (result.loginNeeded) {
      endSessionOf(sender)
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
          <nav className="topnav" aria-label="Account">
            {view === 'trip' ? (
              <>
                <button type="button" className="link-button" onClick={() => setView('account')}>
                  Account
                </button>
                <button type="button" className="link-button" onClick={logOut}>
                  Log out
                </button>
              </>
            ) : (
              <button type="button" className="link-button" onClick={() => setView('trip')}>
                Plan a trip
              </button>
            )}
          </nav>
        )}
      </header>
      {!session && (
        <AuthPage
          submit={authenticate}
          onAuthenticated={(token, expiresIn, email) => saveSession(token, expiresIn, email)}
          notice={notice}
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
