/** What is left of the daily limits on the account page, UI-08 (CR-19, FR-29). */
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { DailyUsage } from '@/account/DailyUsage'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'

import { fakeToken } from './fakeToken'

const USAGE = { routes: { left: 2, limit: 5 }, messages: { left: 0, limit: 50 } }

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(USAGE), { status: 200 })),
  )
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('shows the routes and messages left, also to a screen reader', async () => {
  render(<DailyUsage />)

  const routes = await screen.findByRole('progressbar', { name: 'Routes' })
  expect(routes).toHaveAttribute('aria-valuetext', '2 of 5')
  expect(routes).toHaveAttribute('value', '2')
  expect(screen.getByText('2 of 5')).toBeInTheDocument()
  expect(screen.getByText('0 of 50')).toBeInTheDocument()
  expect(screen.getByText(/after midnight, Istanbul time/)).toBeInTheDocument()
})

it('speaks Turkish', async () => {
  act(() => chooseLanguage('tr'))
  render(<DailyUsage />)

  expect(await screen.findByRole('progressbar', { name: 'Asistan mesajı' })).toBeInTheDocument()
  expect(screen.getByText('2 / 5')).toBeInTheDocument()
})
