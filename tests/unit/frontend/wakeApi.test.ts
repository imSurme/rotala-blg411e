/**
 * Waking the deployed API when the page opens (R-01, WBS-10.4, #47): Render's free plan stops it
 * after 15 idle minutes, so without this the first login or registration waits for the start.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { wakeApi } from '@/api/wakeApi'

const API = 'https://api.example.test'

function stubFetch() {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('wakeApi', () => {
  it('asks the readiness check once, which wakes the API and its database', async () => {
    vi.stubEnv('VITE_API_BASE_URL', `${API}/`)
    const fetchMock = stubFetch()

    await wakeApi()

    expect(fetchMock).toHaveBeenCalledTimes(1)
    // A real Request: it refuses what a browser refuses, such as a GET with a body.
    const sent = new Request(...fetchMock.mock.calls[0])
    expect(sent.url).toBe(`${API}/health/ready`)
    expect(sent.method).toBe('GET')
    // No headers, so no token is sent and the browser needs no preflight.
    expect([...sent.headers.keys()]).toEqual([])
  })

  it.each([undefined, '', '/'])(
    'sends nothing when the API has no address of its own (%j), as in development',
    async (address) => {
      vi.stubEnv('VITE_API_BASE_URL', address)
      const fetchMock = stubFetch()

      await wakeApi()

      expect(fetchMock).not.toHaveBeenCalled()
    },
  )

  it('stays quiet when the API cannot be reached', async () => {
    vi.stubEnv('VITE_API_BASE_URL', API)
    stubFetch().mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(wakeApi()).resolves.toBeUndefined()
  })

  it.each([502, 503])('stays quiet when the answer is %i', async (status) => {
    vi.stubEnv('VITE_API_BASE_URL', API)
    stubFetch().mockResolvedValue(new Response(null, { status }))

    await expect(wakeApi()).resolves.toBeUndefined()
  })
})
