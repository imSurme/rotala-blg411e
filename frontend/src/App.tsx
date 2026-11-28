import { useState } from 'react'

import { logIn, register } from '@/api/auth'
import { submitTripRequest } from '@/api/trips'
import { AuthPage, type AuthMode } from '@/auth/AuthPage'
import { clearSession, currentSession, endSessionOf, saveSession, useSession } from '@/auth/session'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

export const SESSION_ENDED = 'Your session has ended. Log in again to continue.'

const authenticate = (mode: AuthMode, email: string, password: string) =>
  mode === 'login' ? logIn(email, password) : register(email, password)

/**
 * The app shell: the login page while there is no session, then the trip form.
 *
 * The page follows the browser's one session (`useSession`), so a login or log out in another
 * tab shows here at once. The trip form belongs to the account that opened it: when the session
 * ends, the form waits hidden and comes back only if the same account logs in again; any other
 * account gets a fresh form, so a traveler never sees another one's trip (NFR-15). A request is
 * answered for the session that sent it: its 401 ends that session only, never a newer login.
 * Implements FR-13, FR-14 and UC-02 A3.
 */
export default function App() {
  const session = useSession()
  const [formOwner, setFormOwner] = useState<string | null>(session?.userId ?? null)
  if (session && session.userId !== formOwner) setFormOwner(session.userId)

  function logOut() {
    clearSession()
    setFormOwner(null)
  }

  async function planTrip(request: TripRequest): Promise<SubmitResult> {
    const sender = currentSession()
    const result = await submitTripRequest(request, sender?.token ?? null)
    if (!result.ok && result.loginNeeded && sender) endSessionOf(sender)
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
        {session && (
          <button type="button" className="link-button" onClick={logOut}>
            Log out
          </button>
        )}
      </header>
      {!session && (
        <AuthPage
          submit={authenticate}
          onAuthenticated={(token, expiresIn) => saveSession(token, expiresIn)}
          notice={formOwner ? SESSION_ENDED : undefined}
        />
      )}
      {formOwner && (
        <main className="page" hidden={!session}>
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
