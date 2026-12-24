/**
 * Log in and register page, UI-01 (WBS-2.3). Tests FR-08, FR-10 to FR-12, NFR-08, NFR-11 and
 * NFR-16; UC-01 A1 and E1, UC-02 E1; US-05 and US-07.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AuthPage, type AuthSubmit } from '@/auth/AuthPage'
import { chooseLanguage } from '@/i18n'

afterEach(() => chooseLanguage('en'))

const ok = { ok: true as const, token: 't', expiresIn: 3600 }

function setup(submit = vi.fn<AuthSubmit>().mockResolvedValue(ok), notice?: string) {
  const onAuthenticated = vi.fn()
  render(<AuthPage submit={submit} onAuthenticated={onAuthenticated} notice={notice} />)
  return { submit, onAuthenticated, user: userEvent.setup() }
}

async function fillIn(user: ReturnType<typeof userEvent.setup>, email: string, password: string) {
  await user.type(screen.getByLabelText('E-mail address'), email)
  await user.type(screen.getByLabelText('Password'), password)
}

describe('AuthPage', () => {
  it('opens on "Log in" with fields the browser can fill in (FR-11)', () => {
    setup()

    expect(screen.getByRole('tab', { name: 'Log in' })).toHaveAttribute('aria-selected', 'true')
    expect(
      screen.getByText('Log in to plan your next trip or revisit a saved route.'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('E-mail address')).toHaveAttribute('autocomplete', 'email')
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  })

  it('says in one sentence what Rotala does, in both languages (NFR-17)', () => {
    setup()

    expect(
      screen.getByText('A day-by-day Istanbul route for your interests, budget and pace.'),
    ).toBeVisible()
    act(() => chooseLanguage('tr'))
    expect(
      screen.getByText('İlgi alanlarına, bütçene ve tempona göre gün gün İstanbul rotası.'),
    ).toBeVisible()
  })

  it('names the open tab in the title of the page (WCAG 2.4.2)', async () => {
    const { user } = setup()

    expect(document.title).toBe('Log in · Rotala')
    await user.click(screen.getByRole('tab', { name: 'Register' }))
    expect(document.title).toBe('Register · Rotala')
    act(() => chooseLanguage('tr'))
    expect(document.title).toBe('Kayıt ol · Rotala')
  })

  it('logs in and hands over the token (FR-11)', async () => {
    const { submit, onAuthenticated, user } = setup()

    await fillIn(user, 'elena@example.com', 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    expect(submit).toHaveBeenCalledExactlyOnceWith(
      'login',
      'elena@example.com',
      'correct horse battery',
    )
    expect(onAuthenticated).toHaveBeenCalledExactlyOnceWith('t', 3600, 'elena@example.com', 'login')
  })

  it('allows pasting the password (NFR-08)', async () => {
    const { user } = setup()

    await user.click(screen.getByLabelText('Password'))
    await user.paste('a pasted password')

    expect(screen.getByLabelText('Password')).toHaveValue('a pasted password')
  })

  it('registers with the password rules in view (FR-08, UC-01)', async () => {
    const { submit, onAuthenticated, user } = setup()

    await user.click(screen.getByRole('tab', { name: 'Register' }))

    expect(
      screen.getByText('Create an account to plan trips and save your routes.'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password')
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(
      '8 to 128 characters. Common passwords are not accepted.',
    )
    await fillIn(user, 'elena@example.com', 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(submit).toHaveBeenCalledWith('register', 'elena@example.com', 'correct horse battery')
    expect(onAuthenticated).toHaveBeenCalledWith('t', 3600, 'elena@example.com', 'register')
  })

  it("shows a privacy notice that says what is stored, where, and the traveler's rights (NFR-16)", async () => {
    const { user } = setup()
    await user.click(screen.getByRole('tab', { name: 'Register' }))

    const notice = within(screen.getByRole('region', { name: 'Privacy notice' }))
    expect(notice.getByText(/is the data controller/)).toBeInTheDocument()
    expect(notice.getByText(/a hash of your password/)).toBeInTheDocument()
    expect(notice.getByText(/legal basis is KVKK Article 5\(2\)\(c\)/)).toBeInTheDocument() // Q-70
    expect(notice.getByText(/servers in Germany/)).toBeInTheDocument()
    expect(notice.getByText(/never sent to the AI providers/)).toBeInTheDocument()
    expect(notice.getByText(/KVKK Article 11/)).toBeInTheDocument()
    expect(notice.getByText(/under Account, with your password/)).toBeInTheDocument()
  })

  it('says what goes to Google Routes and what the Google Maps link shows (NFR-16, FR-69)', async () => {
    const { user } = setup()
    await user.click(screen.getByRole('tab', { name: 'Register' }))

    const notice = within(screen.getByRole('region', { name: 'Privacy notice' }))
    const routes = notice.getByText(/Google Routes/)
    expect(routes).toHaveTextContent(/including where you stay/)
    expect(routes).toHaveTextContent(/When a public transport trip is planned/) // CR-16
    expect(routes).toHaveTextContent(/where you stay are sent to OpenRouteService/) // FR-31
    expect(routes).toHaveTextContent(/planned departure times/)
    expect(routes).toHaveTextContent(/up to a day in the server's memory/)
    expect(routes).toHaveTextContent(/never written to the database/)
    expect(routes).toHaveTextContent(/"Open in Google Maps" opens google\.com/)

    act(() => chooseLanguage('tr'))
    const turkish = notice.getByText(/Google Routes/)
    expect(turkish).toHaveTextContent(/konakladığın yer dâhil/)
    expect(turkish).toHaveTextContent(/Toplu taşımalı bir gezi planlanırken/)
    expect(turkish).toHaveTextContent(/konakladığın yerin konumu OpenRouteService’e/)
    expect(turkish).toHaveTextContent(/planlanan çıkış saatleri/)
    expect(turkish).toHaveTextContent(/sunucunun belleğinde en fazla bir gün/)
    expect(turkish).toHaveTextContent(/veritabanına hiç yazılmaz/)
    expect(turkish).toHaveTextContent(/google\.com/)
  })

  it('shows one message for a wrong address or password and keeps the address (FR-12)', async () => {
    const { onAuthenticated, user } = setup(
      vi.fn<AuthSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: {},
        message: 'E-mail address or password is incorrect',
      }),
    )

    await fillIn(user, 'elena@example.com', 'wrong password 123')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'E-mail address or password is incorrect',
    )
    expect(screen.getByLabelText('E-mail address')).toHaveValue('elena@example.com')
    expect(onAuthenticated).not.toHaveBeenCalled()
  })

  it('names each invalid field and moves the focus to the first one (FR-10)', async () => {
    const { user } = setup(
      vi.fn<AuthSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: { password: 'This password is too common' },
      }),
    )

    await user.click(screen.getByRole('tab', { name: 'Register' }))
    await fillIn(user, 'elena@example.com', 'password123')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText('This password is too common')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Password')).toHaveFocus()
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(
      '8 to 128 characters. Common passwords are not accepted. This password is too common',
    )
  })

  it('offers to log in with an address that already has an account, keeping it (UC-01 A1)', async () => {
    const { user } = setup(
      vi.fn<AuthSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: { email: 'An account with this e-mail address already exists' },
        emailTaken: true,
      }),
    )
    await user.click(screen.getByRole('tab', { name: 'Register' }))
    await fillIn(user, 'elena@example.com', 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    await user.click(await screen.findByRole('button', { name: 'Log in with this address' }))

    expect(screen.getByRole('tab', { name: 'Log in' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByLabelText('E-mail address')).toHaveValue('elena@example.com')
    expect(
      screen.queryByText('An account with this e-mail address already exists'),
    ).not.toBeInTheDocument()
  })

  it.each([
    ['Log in', 'Log in', 'Logging in is not possible right now. Please try again later.'],
    [
      'Register',
      'Create account',
      'Registration is not possible right now. Please try again later.',
    ],
  ])(
    'on "%s", says that the service is unavailable (UC-01 E1, UC-02 E1)',
    async (tab, button, text) => {
      const { user } = setup(
        vi.fn<AuthSubmit>().mockResolvedValue({ ok: false, fieldErrors: {}, unavailable: true }),
      )

      await user.click(screen.getByRole('tab', { name: tab }))
      await fillIn(user, 'elena@example.com', 'x')
      await user.click(screen.getByRole('button', { name: button }))

      expect(await screen.findByRole('alert')).toHaveTextContent(text)
    },
  )

  it('sends once at a time, keeps the tabs still meanwhile, and recovers from a failure', async () => {
    let fail: (error: Error) => void = () => {}
    const submit = vi
      .fn<AuthSubmit>()
      .mockImplementation(() => new Promise((_, reject) => (fail = reject)))
    const { user } = setup(submit)

    await fillIn(user, 'elena@example.com', 'x')
    const button = screen.getByRole('button', { name: 'Log in' })
    const form = button.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    await vi.waitFor(() => expect(button).toBeDisabled())

    expect(submit).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('tab', { name: 'Register' })).toBeDisabled()
    fail(new Error('unexpected'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
    expect(button).toBeEnabled()
    expect(screen.getByRole('tab', { name: 'Register' })).toBeEnabled()
  })

  it('explains why a login is needed when a session has ended (UC-02 A3)', () => {
    setup(undefined, 'Your session has ended. Log in again to continue.')

    expect(screen.getByRole('status')).toHaveTextContent(
      'Your session has ended. Log in again to continue.',
    )
  })
})
