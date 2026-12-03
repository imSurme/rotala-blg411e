/** Deleting the account through the API (WBS-2.3, contract in #22). Tests FR-17, BR-08 and NFR-11. */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { deleteAccount } from '@/api/account'
import { CONNECTION_FAILED, SOMETHING_WENT_WRONG } from '@/api/http'

function stubFetch(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>()
  if (response instanceof Error) fetchMock.mockRejectedValue(response)
  else fetchMock.mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

afterEach(() => vi.unstubAllGlobals())

describe('deleteAccount', () => {
  it('posts the password with the access token (FR-17)', async () => {
    const fetchMock = stubFetch(new Response(null, { status: 204 }))

    expect(await deleteAccount('correct horse battery', 'the-token')).toEqual({ ok: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/account/delete')
    expect(init?.method).toBe('POST')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer the-token')
    expect(JSON.parse(String(init?.body))).toEqual({ password: 'correct horse battery' })
  })

  it('names a wrong password next to the field and deletes nothing', async () => {
    stubFetch(
      json(422, {
        detail: [
          { type: 'password_incorrect', loc: ['body', 'password'], msg: 'Password is incorrect' },
        ],
      }),
    )

    expect(await deleteAccount('wrong', 'the-token')).toEqual({
      ok: false,
      fieldErrors: { password: 'Password is incorrect' },
    })
  })

  it("shows the API's message for an administrator account (BR-08)", async () => {
    const message = 'Administrator accounts are removed with the setup command, not through the app'
    stubFetch(json(403, { detail: message }))

    expect(await deleteAccount('x', 'the-token')).toEqual({ ok: false, fieldErrors: {}, message })
  })

  it("shows the API's waiting time after too many wrong passwords (NFR-11)", async () => {
    stubFetch(json(429, { detail: 'Too many wrong passwords. Try again in 15 minutes.' }))

    expect(await deleteAccount('x', 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: 'Too many wrong passwords. Try again in 15 minutes.',
    })
  })

  it('asks for a new login when the session has ended (UC-02 A3)', async () => {
    stubFetch(json(401, { detail: 'Not authenticated' }))

    expect(await deleteAccount('x', 'old-token')).toMatchObject({ ok: false, loginNeeded: true })
  })

  it('shows a plain message when the API cannot be reached', async () => {
    stubFetch(new TypeError('Failed to fetch'))

    expect(await deleteAccount('x', 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: CONNECTION_FAILED,
    })
  })

  it('treats only 204 as a deletion', async () => {
    stubFetch(json(200, {}))

    expect(await deleteAccount('x', 'the-token')).toEqual({
      ok: false,
      fieldErrors: {},
      message: SOMETHING_WENT_WRONG,
    })
  })
})
