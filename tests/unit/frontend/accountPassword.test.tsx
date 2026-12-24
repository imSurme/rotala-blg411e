/** Changing the password on the account page, UI-08 (CR-19, NFR-08, NFR-15). */
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { PasswordForm } from '@/account/PasswordForm'
import { currentSession, saveSession } from '@/auth/session'

import { fakeToken } from './fakeToken'

const OLD_TOKEN = fakeToken('elena-id')
const NEW_TOKEN = `${OLD_TOKEN}new`
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })
const changed = () => json(200, { access_token: NEW_TOKEN, token_type: 'bearer', expires_in: 3600 })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  saveSession(OLD_TOKEN, 3600, 'elena@example.com')
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

async function submit() {
  const user = userEvent.setup()
  render(<PasswordForm owner="elena-id" />)
  await user.type(screen.getByLabelText('Current password'), 'correct horse battery')
  await user.type(screen.getByLabelText('New password'), 'staple tram ferry')
  await user.click(screen.getByRole('button', { name: 'Change my password' }))
}

it('changes the password and stays logged in here with the new token', async () => {
  fetchMock.mockResolvedValue(changed())
  await submit()

  expect(await screen.findByRole('status')).toHaveTextContent('Your other devices are logged out.')
  expect(currentSession()).toMatchObject({ token: NEW_TOKEN, email: 'elena@example.com' })
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/v1/account/password')
  expect(JSON.parse(String(init?.body))).toEqual({
    current_password: 'correct horse battery',
    new_password: 'staple tram ferry',
  })
  expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${OLD_TOKEN}`)
  expect(screen.getByLabelText('Current password')).toHaveValue('')
  expect(screen.getByLabelText('New password')).toHaveValue('')
})

it.each([
  ['current_password', 'Current password', 'Password is incorrect'],
  ['new_password', 'New password', 'This password is too common'],
])('names a refused %s next to its field and keeps the session', async (field, label, msg) => {
  fetchMock.mockResolvedValue(json(422, { detail: [{ type: 'x', loc: ['body', field], msg }] }))
  await submit()

  expect(await screen.findByText(msg)).toBeInTheDocument()
  expect(screen.getByLabelText(label)).toHaveAttribute('aria-invalid', 'true')
  expect(currentSession()?.token).toBe(OLD_TOKEN)
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})

it("shows the API's waiting time after too many wrong passwords (NFR-11)", async () => {
  const detail = 'Too many wrong passwords. Try again in 15 minutes.'
  fetchMock.mockResolvedValue(json(429, { detail }))
  await submit()

  expect(await screen.findByRole('alert')).toHaveTextContent(detail)
})

it("never sends one traveler's password with another account's token (NFR-15)", async () => {
  saveSession(fakeToken('caner-id'), 3600, 'caner@example.com')
  await submit()

  expect(fetchMock).not.toHaveBeenCalled()
  expect(currentSession()?.userId).toBe('caner-id')
})

it('never replaces a login made while the answer was on its way (NFR-15)', async () => {
  let answer: (response: Response) => void = () => {}
  fetchMock.mockImplementation(() => new Promise((resolve) => (answer = resolve)))
  await submit()
  act(() => void saveSession(fakeToken('caner-id'), 3600, 'caner@example.com'))

  await act(async () => answer(changed()))

  expect(currentSession()?.userId).toBe('caner-id')
})
