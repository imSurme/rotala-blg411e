/** Requests that are on their way while the password changes (CR-19, NFR-15; Mustafa on #280). */
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import App from '@/App'
import { DailyUsage } from '@/account/DailyUsage'
import { changePassword } from '@/account/changePassword'
import { currentSession, saveSession } from '@/auth/session'

import { fakeToken } from './fakeToken'

vi.mock('@/account/AccountSections', () => ({ AccountSections: () => null }))
vi.mock('@/routes/RouteView', () => ({ RouteView: () => <p>The new route</p> }))

const OLD = fakeToken('elena-id')
const NEW = `${OLD}new`
const USAGE = { routes: { left: 3, limit: 5 }, messages: { left: 50, limit: 50 } }
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })
const unauthorized = () => json(401, { detail: 'Not authenticated' })

/** Each request waits until the test answers it. */
let calls: { url: string; token: string; answer: (response: Response) => void }[]
const call = (url: string, n = 0) => calls.filter((c) => c.url === url)[n]
const answer = (url: string, response: Response, n = 0) =>
  act(async () => call(url, n).answer(response))
const newToken = () => json(200, { access_token: NEW, token_type: 'bearer', expires_in: 3600 })
const PASSWORD = '/api/v1/account/password'
const USAGE_URL = '/api/v1/account/usage'

beforeEach(() => {
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(
      (url, init) =>
        new Promise((resolve) =>
          calls.push({
            url: String(url),
            token: new Headers(init?.headers).get('Authorization')!.replace('Bearer ', ''),
            answer: resolve,
          }),
        ),
    ),
  )
  vi.stubGlobal('scrollTo', vi.fn())
  saveSession(OLD, 3600, 'elena@example.com')
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

const change = () => void changePassword('elena-id', 'old password', 'new password')

it('a section that is loading while the password changes still shows its answer', async () => {
  render(<DailyUsage />)
  change()
  await answer(PASSWORD, newToken())

  await answer(USAGE_URL, json(200, USAGE))

  expect(screen.getByText('3 of 5')).toBeInTheDocument()
})

it('a request refused because of the old token is sent again with the new one', async () => {
  render(<DailyUsage />)
  change()
  await answer(PASSWORD, newToken())

  await answer(USAGE_URL, unauthorized())
  await waitFor(() => expect(call(USAGE_URL, 1)?.token).toBe(NEW))
  await answer(USAGE_URL, json(200, USAGE), 1)

  expect(screen.getByText('3 of 5')).toBeInTheDocument()
  expect(currentSession()?.token).toBe(NEW)
})

it('a 401 that comes before the new token does not log the traveler out', async () => {
  render(<DailyUsage />)
  change()

  await answer(USAGE_URL, unauthorized())
  expect(currentSession()?.token).toBe(OLD)
  await answer(PASSWORD, newToken())
  await waitFor(() => expect(call(USAGE_URL, 1)?.token).toBe(NEW))
  await answer(USAGE_URL, json(200, USAGE), 1)

  expect(screen.getByText('3 of 5')).toBeInTheDocument()
})

it('a 401 still ends the session when the password change is refused', async () => {
  render(<DailyUsage />)
  change()

  await answer(USAGE_URL, unauthorized())
  await answer(PASSWORD, json(422, { detail: [] }))

  await waitFor(() => expect(currentSession()).toBeNull())
  expect(calls).toHaveLength(2)
})

it('a route planned while the password changes opens when it is ready', async () => {
  const user = userEvent.setup()
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Plan my trip' }))
  change()
  await answer(PASSWORD, newToken())

  await answer('/api/v1/routes', json(201, { id: 'new-route' }))

  expect(await screen.findByText('The new route')).toBeInTheDocument()
})
