/**
 * Register and log in through the API (WBS-2.3, contract in #22). Tests FR-08, FR-10, FR-11,
 * FR-12 and NFR-11; UC-01 A1 and E1, UC-02 E1. Messages are the API's (accounts.feature).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { logIn, register } from '@/api/auth'
import { SOMETHING_WENT_WRONG } from '@/api/http'

import { fakeToken } from './fakeToken'

function stubFetch(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>()
  if (response instanceof Error) fetchMock.mockRejectedValue(response)
  else fetchMock.mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const ELENA = fakeToken('elena-id')
const TOKEN = { access_token: ELENA, token_type: 'bearer', expires_in: 3600 }

afterEach(() => vi.unstubAllGlobals())

describe('logIn', () => {
  it('posts the e-mail address and password and returns the token (FR-11)', async () => {
    const fetchMock = stubFetch(json(200, TOKEN))

    expect(await logIn('elena@example.com', 'correct horse battery')).toEqual({
      ok: true,
      token: ELENA,
      expiresIn: 3600,
    })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/login')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({
      email: 'elena@example.com',
      password: 'correct horse battery',
    })
  })

  it("shows the API's message for wrong credentials (FR-12)", async () => {
    stubFetch(json(401, { detail: 'E-mail address or password is incorrect' }))

    expect(await logIn('elena@example.com', 'wrong password 123')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'E-mail address or password is incorrect',
    })
  })

  it("shows the API's message with the waiting time after too many failures (NFR-11)", async () => {
    stubFetch(json(429, { detail: 'Too many failed logins. Try again in 15 minutes.' }))

    expect(await logIn('elena@example.com', 'x')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'Too many failed logins. Try again in 15 minutes.',
    })
  })

  it('reports the service as unavailable when the API cannot be reached (UC-02 E1)', async () => {
    stubFetch(new TypeError('Failed to fetch'))

    expect(await logIn('elena@example.com', 'x')).toEqual({
      ok: false,
      fieldErrors: {},
      unavailable: true,
    })
  })

  it('reports the service as unavailable on a server error (UC-02 E1)', async () => {
    stubFetch(new Response('Bad gateway', { status: 502 }))

    expect(await logIn('elena@example.com', 'x')).toEqual({
      ok: false,
      fieldErrors: {},
      unavailable: true,
    })
  })

  it('accepts no answer without a token that names an account', async () => {
    stubFetch(json(200, { ...TOKEN, access_token: 'not-a-jwt' }))

    expect(await logIn('elena@example.com', 'x')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })
})

describe('register', () => {
  it('posts the new account and returns the token, so the guest is logged in (FR-08)', async () => {
    const fetchMock = stubFetch(json(201, TOKEN))

    expect(await register('elena@example.com', 'correct horse battery')).toEqual({
      ok: true,
      token: ELENA,
      expiresIn: 3600,
    })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/auth/register')
  })

  it("names each invalid field with the API's message (FR-10)", async () => {
    stubFetch(
      json(422, {
        detail: [
          {
            type: 'password_too_common',
            loc: ['body', 'password'],
            msg: 'This password is too common',
          },
        ],
      }),
    )

    expect(await register('elena@example.com', 'password123')).toEqual({
      ok: false,
      fieldErrors: { password: 'This password is too common' },
    })
  })

  it('says when the address already has an account, so the page can offer a login (UC-01 A1)', async () => {
    stubFetch(
      json(422, {
        detail: [
          {
            type: 'email_taken',
            loc: ['body', 'email'],
            msg: 'An account with this e-mail address already exists',
          },
        ],
      }),
    )

    expect(await register('ELENA@example.com', 'correct horse battery')).toEqual({
      ok: false,
      fieldErrors: { email: 'An account with this e-mail address already exists' },
      emailTaken: true,
    })
  })
})
