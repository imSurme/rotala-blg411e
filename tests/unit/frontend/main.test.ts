/** The page's entry point: it wakes the API before the traveler sends anything (R-01, #47). */
import { act, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

// Loaded here, outside the test's time limit: the icon package makes the first import slow.
import '@/App'

const API = 'https://api.example.test'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

it('wakes the API once when the page opens, without waiting for the answer to show it', async () => {
  vi.stubEnv('VITE_API_BASE_URL', API)
  const fetchMock = vi.fn<typeof fetch>().mockReturnValue(new Promise(() => {}))
  vi.stubGlobal('fetch', fetchMock)
  document.body.innerHTML = '<div id="root"></div>'

  await act(() => import('@/main'))

  expect(await screen.findByRole('link', { name: 'Rotala home' })).toBeInTheDocument()
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([`${API}/health/ready`])
})
