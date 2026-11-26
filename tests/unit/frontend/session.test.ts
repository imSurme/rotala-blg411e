/** The access token in the browser (WBS-2.3). Tests FR-11 and FR-13. */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { clearSession, getAccessToken, getSessionEmail, saveSession } from '@/auth/session'

afterEach(() => {
  localStorage.clear()
  vi.restoreAllMocks()
})

describe('session', () => {
  it('keeps the token until it expires (FR-11)', () => {
    saveSession('the-token', 3600, 1_000_000)

    expect(getAccessToken(1_000_000 + 3_599_000)).toBe('the-token')
    expect(getAccessToken(1_000_000 + 3_600_000)).toBeNull()
  })

  it('remembers the e-mail address of the login for the account page', () => {
    saveSession('the-token', 3600, 0, 'elena@example.com')

    expect(getSessionEmail(0)).toBe('elena@example.com')
    expect(getSessionEmail(3_600_000)).toBeNull()
  })

  it('is shared by the tabs of the browser', () => {
    saveSession('the-token', 3600, 0)

    expect(localStorage.length).toBe(1)
  })

  it('leaves no token in the browser after logging out (FR-13)', () => {
    saveSession('the-token', 3600, 0)

    clearSession()

    expect(getAccessToken(0)).toBeNull()
    expect(localStorage.length).toBe(0)
  })

  it('reads a damaged entry as no session', () => {
    localStorage.setItem('rotala.session', '{not json')

    expect(getAccessToken(0)).toBeNull()
  })

  it('works without browser storage, e.g. when the browser blocks it', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })

    expect(() => saveSession('the-token', 3600, 0)).not.toThrow()
    expect(getAccessToken(0)).toBeNull()
    expect(() => clearSession()).not.toThrow()
  })
})
