/**
 * Moving between the login page and the trip form (WBS-2.3). Tests FR-13, FR-14 and US-07;
 * UC-02 A3.
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { saveSession } from '@/auth/session'

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

async function logIn(user: ReturnType<typeof userEvent.setup>) {
  fetchMock.mockResolvedValueOnce(
    json(200, {
      access_token: 'new-token',
      token_type: 'bearer',
      expires_in: 3600,
    }),
  )
  await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
  await user.type(screen.getByLabelText('Password'), 'correct horse battery')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
}

describe('App', () => {
  it('asks a guest to log in first and then shows the trip form (FR-14, US-07)', async () => {
    const user = userEvent.setup()
    render(<App />)

    expect(screen.queryByLabelText('Start date')).not.toBeInTheDocument()
    await logIn(user)

    expect(await screen.findByLabelText('Start date')).toBeVisible()
  })

  it('shows the trip form at once while the stored token is valid', () => {
    saveSession('stored-token', 3600)
    render(<App />)

    expect(screen.getByLabelText('Start date')).toBeVisible()
  })

  it('sends the trip request with the token of the login (FR-14)', async () => {
    saveSession('stored-token', 3600)
    const user = userEvent.setup()
    render(<App />)
    fetchMock.mockResolvedValueOnce(json(501, { detail: 'Route planning is not available yet.' }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Authorization')).toBe(
      'Bearer stored-token',
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Route planning is not available yet.',
    )
  })

  it('logs out: the token is gone and the login page shows (FR-13)', async () => {
    saveSession('stored-token', 3600)
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Log out' }))

    expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
    expect(localStorage.length).toBe(0)
  })

  it('asks for a new login when the session ends and keeps the entered trip (UC-02 A3)', async () => {
    saveSession('old-token', 3600)
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Your session has ended. Log in again to continue.',
    )
    expect(localStorage.length).toBe(0)
    await logIn(user)
    expect(await screen.findByLabelText('Budget (TL)')).toHaveValue('3000')
  })

  it('opens the account page and deletes the account: the token is gone (FR-17)', async () => {
    saveSession('stored-token', 3600, Date.now(), 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Account' }))
    expect(screen.getByText('elena@example.com')).toBeInTheDocument()
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Your account and all your routes have been deleted.',
    )
    expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
    expect(localStorage.length).toBe(0)
  })

  it('goes back from the account page to the trip form', async () => {
    saveSession('stored-token', 3600)
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Account' }))
    await user.click(screen.getByRole('button', { name: 'Plan a trip' }))

    expect(screen.getByLabelText('Start date')).toBeVisible()
  })
})
