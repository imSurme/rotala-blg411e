import { useState } from 'react'

import { deleteAccount } from '@/api/account'
import { logIn, register } from '@/api/auth'
import { submitTripRequest } from '@/api/trips'
import { AccountPage } from '@/auth/AccountPage'
import { AuthPage, type AuthMode } from '@/auth/AuthPage'
import { clearSession, getAccessToken, getSessionEmail, saveSession } from '@/auth/session'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'
export const ACCOUNT_DELETED = 'Your account and all your routes have been deleted.'

const authenticate = (mode: AuthMode, email: string, password: string) =>
  mode === 'login' ? logIn(email, password) : register(email, password)

/**
 * The app shell: the login page until there is a valid token, then the trip form. When the
 * session ends during use, the login page asks for a new login and the form keeps what was
 * entered, hidden until then. "Account" opens the account page (UI-08). Implements FR-13, FR-14,
 * FR-17 and UC-02 A3.
 */
export default function App() {
  const [token, setToken] = useState(() => getAccessToken())
  // Mounted after the first login; kept (hidden) while a session is renewed, dropped on log out.
  const [formMounted, setFormMounted] = useState(token !== null)
  const [notice, setNotice] = useState<string>()
  const [view, setView] = useState<'trip' | 'account'>('trip')

  function handleAuthenticated(newToken: string, expiresIn: number, email: string) {
    saveSession(newToken, expiresIn, Date.now(), email)
    setToken(newToken)
    setFormMounted(true)
    setNotice(undefined)
  }

  function endSession(nextNotice?: string) {
    clearSession()
    setToken(null)
    setFormMounted(false)
    setView('trip')
    setNotice(nextNotice)
  }

  const logOut = () => endSession()

  /** After a 401 the login page asks for a new login; the open page keeps its values. */
  function sessionEnded(result: SubmitResult): SubmitResult {
    if (!result.ok && result.loginNeeded) {
      clearSession()
      setToken(null)
      setNotice(SESSION_ENDED)
    }
    return result
  }

  async function planTrip(request: TripRequest): Promise<SubmitResult> {
    return sessionEnded(await submitTripRequest(request, () => getAccessToken()))
  }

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
        {token && (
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
      {!token && (
        <AuthPage submit={authenticate} onAuthenticated={handleAuthenticated} notice={notice} />
      )}
      {token && view === 'account' && (
        <AccountPage
          email={getSessionEmail()}
          submitDeletion={async (password) =>
            sessionEnded(await deleteAccount(password, getAccessToken()))
          }
          onLogOut={logOut}
          onDeleted={() => endSession(ACCOUNT_DELETED)}
        />
      )}
      {formMounted && (
        <main className="page" hidden={!token || view !== 'trip'}>
          <div className="intro">
            <h1>Plan your days in Istanbul</h1>
            <p>
              Tell us when you are coming, what you can spend and what you enjoy. Rotala builds a
              day-by-day route from real places, with their opening hours and ticket prices.
            </p>
          </div>
          <TripForm onSubmit={planTrip} />
        </main>
      )}
    </>
  )
}
