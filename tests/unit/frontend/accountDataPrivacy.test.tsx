/** "My data and privacy" on the account page, UI-08 (CR-19, NFR-15, NFR-16). */
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { DataPrivacy } from '@/account/DataPrivacy'
import { saveSession } from '@/auth/session'
import { chooseLanguage } from '@/i18n'

import { fakeToken } from './fakeToken'

const EXPORT = { account: { email: 'elena@example.com' }, routes: [], reviews: [] }
let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
let saved: { name: string; blob: Blob } | undefined

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  saved = undefined
  let blob: Blob
  // jsdom has neither object URLs nor downloads.
  URL.createObjectURL = vi.fn((next) => {
    blob = next as Blob
    return 'blob:rotala'
  })
  URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved = { name: this.download, blob }
  })
  saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
})
afterEach(() => {
  act(() => chooseLanguage('en'))
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('says what is stored and what never goes to the AI, with the whole notice', async () => {
  render(<DataPrivacy />)

  expect(screen.getByText('Where you stay')).toBeInTheDocument()
  expect(screen.getByText(/never the password itself$/)).toBeInTheDocument()
  expect(screen.getByText(/does go to the AI/)).toBeInTheDocument()
  expect(screen.getByText(/KVKK Article 11/)).not.toBeVisible()
  await userEvent.setup().click(screen.getByText('Read the whole privacy notice'))
  expect(screen.getByText(/KVKK Article 11/)).toBeVisible()
  expect(fetchMock).not.toHaveBeenCalled()
})

it('downloads the data as one JSON file', async () => {
  fetchMock.mockResolvedValue(new Response(JSON.stringify(EXPORT), { status: 200 }))
  render(<DataPrivacy />)

  await userEvent.setup().click(screen.getByRole('button', { name: 'Download my data' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Your data has been downloaded.')
  expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/account/export')
  expect(saved?.name).toMatch(/^rotala-\d{4}-\d{2}-\d{2}\.json$/)
  expect(saved?.blob.type).toBe('application/json')
})

it('saves no file when the answer fails, and can be tried again', async () => {
  fetchMock.mockResolvedValue(new Response('{}', { status: 500 }))
  act(() => chooseLanguage('tr'))
  render(<DataPrivacy />)

  await userEvent.setup().click(screen.getByRole('button', { name: 'Verilerimi indir' }))

  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(saved).toBeUndefined()
  expect(screen.getByRole('button', { name: 'Verilerimi indir' })).toBeEnabled()
})
