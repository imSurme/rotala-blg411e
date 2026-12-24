import { useSyncExternalStore } from 'react'

/**
 * The login of this browser (WBS-2.3).
 *
 * One session is shared by all tabs: it lives in `localStorage`, and every tab follows a login or
 * log out made in another one (the `storage` event), so a page never shows one account while it
 * sends another account's token. A session names its account (the token's `sub`), which lets the
 * app tell a renewed login of the same traveler from a different traveler, and the address of the
 * login, which the account page shows (the API has no endpoint that returns it). It expires with the
 * token (60 minutes, FR-11); an expired session is removed from the browser. Logging out removes
 * it (FR-13). A browser that blocks storage simply has no session.
 */
export interface Session {
  token: string
  /** The account the token belongs to: the JWT's `sub`, the user's id. */
  userId: string
  /** The address of the login, in lower case as the API stores it. */
  email: string
  /** Milliseconds since the epoch. */
  expiresAt: number
}

const KEY = 'rotala.session'
/** Written and removed at once on a log out, so only the `storage` events of other tabs see it. */
const LOGOUT_KEY = 'rotala.logout'
const listeners = new Set<() => void>()

/** The account named by an access token, or null for anything that is not one of ours. */
export function userIdFromToken(token: string): string | null {
  const payload = token.split('.')[1]
  if (!payload) return null
  try {
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/')
    const claims: unknown = JSON.parse(atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, '=')))
    const sub = (claims as { sub?: unknown } | null)?.sub
    return typeof sub === 'string' && sub !== '' ? sub : null
  } catch {
    return null
  }
}

function readRaw(): string | null {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

function parse(raw: string | null): Session | null {
  if (raw === null) return null
  try {
    const value = JSON.parse(raw) as Partial<Session> | null
    if (
      typeof value?.token === 'string' &&
      typeof value.userId === 'string' &&
      typeof value.email === 'string' &&
      typeof value.expiresAt === 'number'
    ) {
      const { token, userId, email, expiresAt } = value
      return { token, userId, email, expiresAt }
    }
  } catch {
    // A damaged entry is no session.
  }
  return null
}

function write(raw: string | null): void {
  try {
    if (raw === null) localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, raw)
  } catch {
    // Storage blocked: there is no session to keep.
  }
  listeners.forEach((listener) => listener())
}

let cache: { raw: string | null; session: Session | null } = { raw: null, session: null }

/**
 * The current session, or null when there is none or it has expired. The same object comes back
 * until the session changes, as `useSyncExternalStore` requires.
 */
export function currentSession(now = Date.now()): Session | null {
  const raw = readRaw()
  if (raw !== cache.raw) cache = { raw, session: parse(raw) }
  const session = cache.session
  return session && now < session.expiresAt ? session : null
}

/** Keeps the token of a login or registration. Implements FR-11. */
export function saveSession(
  token: string,
  expiresInSeconds: number,
  email: string,
  now = Date.now(),
): Session | null {
  const userId = userIdFromToken(token)
  if (!userId) return null
  const session: Session = { token, userId, email, expiresAt: now + expiresInSeconds * 1000 }
  write(JSON.stringify(session))
  return currentSession(now)
}

/** Ends the session: the browser keeps no token. Implements FR-13. */
export function clearSession(): void {
  write(null)
}

/**
 * Logs out on purpose and tells the other tabs who did. An expired token or a 401 removes the same
 * entry, and then the traveler logs in again and continues (UC-02 A3); after a log out nothing of
 * them may stay on any page. Nothing is left in the storage. Implements FR-13 and NFR-15.
 */
export function logOutEverywhere(): void {
  const session = parse(readRaw())
  clearSession()
  if (!session) return
  try {
    localStorage.setItem(LOGOUT_KEY, session.userId)
    localStorage.removeItem(LOGOUT_KEY)
  } catch {
    // Storage blocked: no other tab shares this session.
  }
}

/**
 * Logs out `session`, the one the page shows, if it is still the browser's session; otherwise
 * another tab has logged in since, and the page only catches up with that newer login, which
 * stays. Returns whether `session` was logged out. Implements FR-13 and NFR-15.
 */
export function logOutOf(session: Session): boolean {
  if (parse(readRaw())?.token !== session.token) {
    refreshSession()
    return false
  }
  logOutEverywhere()
  return true
}

/** Calls `listener` with the account that logged out in another tab; returns the way to stop. */
export function onLogOutElsewhere(listener: (userId: string) => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === LOGOUT_KEY && event.newValue) listener(event.newValue)
  }
  window.addEventListener('storage', onStorage)
  return () => window.removeEventListener('storage', onStorage)
}

/** Makes the page follow the stored session now, before the `storage` event of another tab. */
export function refreshSession(): void {
  listeners.forEach((listener) => listener())
}

/**
 * Ends `session` if it is still the current one. A late answer to a request sent by an older
 * login (a 401, a deletion) must never end a newer login.
 */
export function endSessionOf(session: Session): void {
  if (parse(readRaw())?.token === session.token) clearSession()
}

/** Removes a stored session that has expired or cannot be read, so no old token stays behind. */
function removeExpired(now = Date.now()): void {
  const raw = readRaw()
  if (raw !== null && currentSession(now) === null) write(null)
}

/**
 * Calls `listener` when the session changes: a login or log out in this tab or another one, or
 * the expiry of the token. Returns the function that stops listening.
 */
export function subscribe(listener: () => void): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined
  const watchExpiry = () => {
    clearTimeout(timer)
    const session = currentSession()
    if (session) timer = setTimeout(removeExpired, Math.max(0, session.expiresAt - Date.now()))
  }
  const onChange = () => {
    listener()
    watchExpiry()
  }
  const onStorage = (event: StorageEvent) => {
    if (event.key === KEY || event.key === null) onChange()
  }

  listeners.add(onChange)
  window.addEventListener('storage', onStorage)
  removeExpired()
  watchExpiry()
  return () => {
    listeners.delete(onChange)
    window.removeEventListener('storage', onStorage)
    clearTimeout(timer)
  }
}

/** The current session, re-rendering the component whenever it changes. */
export function useSession(): Session | null {
  return useSyncExternalStore(subscribe, () => currentSession())
}

/** The password change that is running, if any: it replaces the token of the same traveler. */
let renewal: Promise<unknown> | null = null

/** Runs a change that saves a new token itself; a 401 of another request waits for its end. */
export async function renewSession<T>(change: () => Promise<T>): Promise<T> {
  const running = change()
  renewal = running
  try {
    return await running
  } finally {
    if (renewal === running) renewal = null
  }
}

const loginNeeded = (result: unknown) => !!(result as { loginNeeded?: boolean }).loginNeeded

/**
 * Sends a request as the current session and reports whether the browser still belongs to the same
 * traveler when the answer arrives. A 401 ends the session that sent the request, never a newer
 * login (UC-02 A3); callers apply other effects only while `current` is true. When the password
 * was changed meanwhile, a 401 was about the old token: nothing was done, so the request is sent
 * once more with the new one (CR-19).
 */
export async function withSession<T>(
  send: (token: string | null) => Promise<T>,
): Promise<{ result: T; current: boolean }> {
  let sender = currentSession()
  let result = await send(sender?.token ?? null)
  if (sender && loginNeeded(result)) {
    await renewal?.catch(() => undefined)
    const now = currentSession()
    if (now && now.userId === sender.userId && now.token !== sender.token) {
      sender = now
      result = await send(now.token)
    }
  }
  const current = sender !== null && currentSession()?.userId === sender.userId
  if (sender && current && loginNeeded(result)) endSessionOf(sender)
  return { result, current }
}
