/** The login of this browser, shared by its tabs (WBS-2.3). Tests FR-11, FR-13 and FR-14. */
import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  clearSession,
  currentSession,
  endSessionOf,
  logOutOf,
  saveSession,
  subscribe,
  userIdFromToken,
} from '@/auth/session'

import { fakeToken } from './fakeToken'

const ELENA = fakeToken('elena-id')
const CANER = fakeToken('caner-id')

afterEach(() => {
  localStorage.clear()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('userIdFromToken', () => {
  it("reads the account from the token's subject", () => {
    expect(userIdFromToken(ELENA)).toBe('elena-id')
  })

  it('reads nothing from a token that is not a JWT', () => {
    expect(userIdFromToken('not-a-token')).toBeNull()
    expect(userIdFromToken('a.%%%.c')).toBeNull()
  })
})

describe('session', () => {
  it('keeps the login until it expires (FR-11)', () => {
    saveSession(ELENA, 3600, 'someone@example.com', 1_000_000)

    expect(currentSession(1_000_000 + 3_599_000)).toMatchObject({
      token: ELENA,
      userId: 'elena-id',
    })
    expect(currentSession(1_000_000 + 3_600_000)).toBeNull()
  })

  it('remembers the address of the login for the account page', () => {
    saveSession(ELENA, 3600, 'elena@example.com')

    expect(currentSession()?.email).toBe('elena@example.com')
  })

  it('treats a stored session without an address as no session, so the traveler logs in again', () => {
    localStorage.setItem(
      'rotala.session',
      JSON.stringify({ token: ELENA, userId: 'elena-id', expiresAt: Date.now() + 3_600_000 }),
    )

    expect(currentSession()).toBeNull()
  })

  it('returns the same object until the session changes, as React needs', () => {
    saveSession(ELENA, 3600, 'someone@example.com')

    expect(currentSession()).toBe(currentSession())
  })

  it('does not keep a token that names no account', () => {
    expect(saveSession('not-a-token', 3600, 'someone@example.com')).toBeNull()
    expect(localStorage.length).toBe(0)
  })

  it('leaves nothing in the browser after logging out (FR-13)', () => {
    saveSession(ELENA, 3600, 'someone@example.com')

    clearSession()

    expect(currentSession()).toBeNull()
    expect(localStorage.length).toBe(0)
  })

  it('ends only the session that sent a request, never a newer login', () => {
    const old = saveSession(ELENA, 3600, 'someone@example.com')!
    saveSession(CANER, 3600, 'someone@example.com')

    endSessionOf(old)

    expect(currentSession()?.userId).toBe('caner-id')
    endSessionOf(currentSession()!)
    expect(currentSession()).toBeNull()
  })

  it('logs out only the session it is given, and tells the other tabs only then (FR-13)', () => {
    const old = saveSession(ELENA, 3600, 'someone@example.com')!
    saveSession(CANER, 3600, 'someone@example.com')
    const broadcast = vi.spyOn(Storage.prototype, 'setItem')

    expect(logOutOf(old)).toBe(false)
    expect(currentSession()?.userId).toBe('caner-id')
    expect(broadcast).not.toHaveBeenCalled()

    expect(logOutOf(currentSession()!)).toBe(true)
    expect(currentSession()).toBeNull()
    expect(broadcast).toHaveBeenCalledWith('rotala.logout', 'caner-id')
  })

  it('reads a damaged entry as no session', () => {
    localStorage.setItem('rotala.session', '{not json')

    expect(currentSession()).toBeNull()
  })

  it('works when the browser blocks storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })

    expect(() => saveSession(ELENA, 3600, 'someone@example.com')).not.toThrow()
    expect(currentSession()).toBeNull()
    expect(() => clearSession()).not.toThrow()
  })
})

describe('subscribe', () => {
  it('tells this tab about a login and a log out in this tab', () => {
    const listener = vi.fn()
    const stop = subscribe(listener)

    saveSession(ELENA, 3600, 'someone@example.com')
    clearSession()
    stop()
    saveSession(ELENA, 3600, 'someone@example.com')

    expect(listener).toHaveBeenCalledTimes(2)
  })

  it('tells this tab about a login in another tab', () => {
    const listener = vi.fn()
    const stop = subscribe(listener)

    localStorage.setItem(
      'rotala.session',
      JSON.stringify({
        token: CANER,
        userId: 'caner-id',
        email: 'caner@example.com',
        expiresAt: Date.now() + 3_600_000,
      }),
    )
    window.dispatchEvent(new StorageEvent('storage', { key: 'rotala.session' }))
    stop()

    expect(listener).toHaveBeenCalledOnce()
    expect(currentSession()?.userId).toBe('caner-id')
  })

  it('removes an expired session from the browser and says so', () => {
    vi.useFakeTimers()
    saveSession(ELENA, 60, 'someone@example.com')
    const listener = vi.fn()
    const stop = subscribe(listener)

    vi.advanceTimersByTime(60_001)
    stop()

    expect(listener).toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })
})
