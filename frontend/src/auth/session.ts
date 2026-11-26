/**
 * The access token in the browser. It is kept in `localStorage`, so every tab of the browser
 * shares one login (a route can be open in two tabs, FR-63), with the time it expires (60 minutes,
 * FR-11). Logging out removes it (FR-13). A browser that blocks storage simply has no session.
 */
const KEY = 'rotala.session'

interface StoredSession {
  token: string
  expiresAt: number
  /** The address of the login, shown on the account page; the API has no endpoint for it. */
  email?: string
}

/** Keeps the token of a login or registration. Implements FR-11. */
export function saveSession(
  token: string,
  expiresInSeconds: number,
  now = Date.now(),
  email?: string,
): void {
  const session: StoredSession = {
    token,
    expiresAt: now + expiresInSeconds * 1000,
    email,
  }
  try {
    localStorage.setItem(KEY, JSON.stringify(session))
  } catch {
    // Storage blocked: the traveler logs in again on the next page load.
  }
}

function readSession(now: number): StoredSession | null {
  try {
    const session = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Partial<StoredSession> | null
    if (typeof session?.token === 'string' && typeof session.expiresAt === 'number') {
      return now < session.expiresAt ? (session as StoredSession) : null
    }
  } catch {
    // A damaged entry or blocked storage counts as no session.
  }
  return null
}

/** The stored token while it is valid, otherwise null. */
export function getAccessToken(now = Date.now()): string | null {
  return readSession(now)?.token ?? null
}

/** The e-mail address of the current login, or null. */
export function getSessionEmail(now = Date.now()): string | null {
  const email = readSession(now)?.email
  return typeof email === 'string' ? email : null
}

/** Removes the token from the browser. Implements FR-13. */
export function clearSession(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    // Nothing stored.
  }
}
