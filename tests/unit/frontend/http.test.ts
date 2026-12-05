/**
 * Where the frontend sends its API calls (WBS-10.4, #47): to `VITE_API_BASE_URL` when the build
 * sets it, as staging does, so that the API sees each user's own address (Q-50, NFR-11);
 * otherwise to `/api` on the page's own origin, which Vite forwards to the backend in
 * development.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { logIn } from '@/api/auth'
import { apiUrl, postJson } from '@/api/http'

const API = 'https://api.example.test'

function stubFetch() {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('apiUrl', () => {
  it('keeps the path on the page origin when no API address is set', () => {
    vi.stubEnv('VITE_API_BASE_URL', undefined)

    expect(apiUrl('/api/v1/auth/login')).toBe('/api/v1/auth/login')
  })

  it('keeps the path on the page origin when the API address is empty', () => {
    vi.stubEnv('VITE_API_BASE_URL', '')

    expect(apiUrl('/api/v1/auth/login')).toBe('/api/v1/auth/login')
  })

  it('puts the API address in front of the path', () => {
    vi.stubEnv('VITE_API_BASE_URL', API)

    expect(apiUrl('/api/v1/auth/login')).toBe(`${API}/api/v1/auth/login`)
  })

  it('ignores slashes at the end of the API address', () => {
    vi.stubEnv('VITE_API_BASE_URL', `${API}//`)

    expect(apiUrl('/api/v1/auth/login')).toBe(`${API}/api/v1/auth/login`)
  })
})

describe('postJson', () => {
  it('sends the request to the API address', async () => {
    vi.stubEnv('VITE_API_BASE_URL', API)
    const fetchMock = stubFetch()

    await postJson('/api/v1/account/delete', { password: 'x' }, 'token')

    expect(fetchMock.mock.calls[0][0]).toBe(`${API}/api/v1/account/delete`)
  })

  it('sends logins to the API address as well (NFR-11)', async () => {
    vi.stubEnv('VITE_API_BASE_URL', API)
    const fetchMock = stubFetch()

    await logIn('elena@example.com', 'correct horse battery')

    expect(fetchMock.mock.calls[0][0]).toBe(`${API}/api/v1/auth/login`)
  })
})
