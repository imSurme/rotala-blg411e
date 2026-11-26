/**
 * Log in and register page, UI-01 (WBS-2.3). Tests FR-08, FR-10 to FR-12, NFR-08, NFR-11 and
 * NFR-16; US-05 and US-07.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { AuthPage, type AuthSubmit } from '@/auth/AuthPage'

const ok = { ok: true as const, token: 't', expiresIn: 3600 }

function setup(submit = vi.fn<AuthSubmit>().mockResolvedValue(ok), notice?: string) {
  const onAuthenticated = vi.fn()
  render(<AuthPage submit={submit} onAuthenticated={onAuthenticated} notice={notice} />)
  return { submit, onAuthenticated, user: userEvent.setup() }
}

describe('AuthPage', () => {
  it('opens on "Log in" with fields the browser can fill in (FR-11)', () => {
    setup()

    expect(screen.getByRole('tab', { name: 'Log in' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByLabelText('E-mail address')).toHaveAttribute('autocomplete', 'email')
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  })

  it('logs in and hands over the token (FR-11)', async () => {
    const { submit, onAuthenticated, user } = setup()

    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    expect(submit).toHaveBeenCalledExactlyOnceWith(
      'login',
      'elena@example.com',
      'correct horse battery',
    )
    expect(onAuthenticated).toHaveBeenCalledExactlyOnceWith('t', 3600, 'elena@example.com')
  })

  it('allows pasting the password (NFR-08)', async () => {
    const { user } = setup()

    await user.click(screen.getByLabelText('Password'))
    await user.paste('a pasted password')

    expect(screen.getByLabelText('Password')).toHaveValue('a pasted password')
  })

  it('shows the password rules and the privacy notice on "Register" (UC-01, NFR-16)', async () => {
    const { submit, onAuthenticated, user } = setup()

    await user.click(screen.getByRole('tab', { name: 'Register' }))

    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password')
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(
      '8 to 128 characters. Common passwords are not accepted.',
    )
    expect(screen.getByRole('region', { name: 'Privacy notice' })).toBeInTheDocument()

    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(submit).toHaveBeenCalledWith('register', 'elena@example.com', 'correct horse battery')
    expect(onAuthenticated).toHaveBeenCalledWith('t', 3600, 'elena@example.com')
  })

  it('shows one message for a wrong address or password and keeps the address (FR-12)', async () => {
    const { onAuthenticated, user } = setup(
      vi.fn<AuthSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: {},
        message: 'E-mail address or password is incorrect',
      }),
    )

    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong password 123')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'E-mail address or password is incorrect',
    )
    expect(screen.getByLabelText('E-mail address')).toHaveValue('elena@example.com')
    expect(onAuthenticated).not.toHaveBeenCalled()
  })

  it('names each invalid field of a registration (FR-10)', async () => {
    const { user } = setup(
      vi.fn<AuthSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: {
          email: 'An account with this e-mail address already exists',
          password: 'This password is too common',
        },
      }),
    )

    await user.click(screen.getByRole('tab', { name: 'Register' }))
    await user.type(screen.getByLabelText('E-mail address'), 'ELENA@example.com')
    await user.type(screen.getByLabelText('Password'), 'password123')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(
      await screen.findByText('An account with this e-mail address already exists'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('E-mail address')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription(
      '8 to 128 characters. Common passwords are not accepted. This password is too common',
    )
  })

  it('shows a plain message when sending fails and sends once at a time', async () => {
    let fail: (error: Error) => void = () => {}
    const submit = vi
      .fn<AuthSubmit>()
      .mockImplementation(() => new Promise((_, reject) => (fail = reject)))
    const { user } = setup(submit)

    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'x')
    const button = screen.getByRole('button', { name: 'Log in' })
    // Two submits in the same tick, before React disables the button.
    const form = button.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    await vi.waitFor(() => expect(button).toBeDisabled())

    expect(submit).toHaveBeenCalledTimes(1)
    fail(new Error('unexpected'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
    expect(button).toBeEnabled()
  })

  it('explains why a login is needed when a session has ended (UC-02 A3)', () => {
    setup(undefined, 'Your session has ended. Log in again to continue.')

    expect(screen.getByRole('status')).toHaveTextContent(
      'Your session has ended. Log in again to continue.',
    )
  })
})
