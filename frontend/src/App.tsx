import { useState } from 'react'

import { logIn, register } from '@/api/auth'
import { submitTripRequest } from '@/api/trips'
import { AuthPage, type AuthMode } from '@/auth/AuthPage'
import { clearSession, getAccessToken, saveSession } from '@/auth/session'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'

const authenticate = (mode: AuthMode, email: string, password: string) =>
  mode === 'login' ? logIn(email, password) : register(email, password)

/**
 * The app shell: the login page until there is a valid token, then the trip form. When the
 * session ends during use, the login page asks for a new login and the form keeps what was
 * entered, hidden until then. Implements FR-13, FR-14 and UC-02 A3.
 */
export default function App() {
  const [token, setToken] = useState(() => getAccessToken())
  // Mounted after the first login; kept (hidden) while a session is renewed, dropped on log out.
  const [formMounted, setFormMounted] = useState(token !== null)
  const [notice, setNotice] = useState<string>()

  function handleAuthenticated(newToken: string, expiresIn: number) {
    saveSession(newToken, expiresIn)
    setToken(newToken)
    setFormMounted(true)
    setNotice(undefined)
  }

  function logOut() {
    clearSession()
    setToken(null)
    setFormMounted(false)
    setNotice(undefined)
  }

  async function planTrip(request: TripRequest): Promise<SubmitResult> {
    const result = await submitTripRequest(request, () => getAccessToken())
    if (!result.ok && result.loginNeeded) {
      clearSession()
      setToken(null)
      setNotice(SESSION_ENDED)
    }
    return result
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
          <button type="button" className="link-button" onClick={logOut}>
            Log out
          </button>
        )}
      </header>
      {!token && (
        <AuthPage submit={authenticate} onAuthenticated={handleAuthenticated} notice={notice} />
      )}
      {formMounted && (
        <main className="page" hidden={!token}>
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
