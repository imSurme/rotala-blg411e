/** Account page, UI-08 (WBS-2.3). Tests FR-13 and FR-17; US-05. */
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { AccountPage, type DeleteSubmit } from '@/auth/AccountPage'

function setup(submit = vi.fn<DeleteSubmit>().mockResolvedValue({ ok: true })) {
  const onLogOut = vi.fn()
  const onDeleted = vi.fn()
  render(
    <AccountPage
      email="elena@example.com"
      submitDeletion={submit}
      onLogOut={onLogOut}
      onDeleted={onDeleted}
    />,
  )
  return { submit, onLogOut, onDeleted, user: userEvent.setup() }
}

describe('AccountPage', () => {
  it('shows who is logged in and logs out (FR-13)', async () => {
    const { onLogOut, user } = setup()

    expect(screen.getByText('elena@example.com')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Log out' }))

    expect(onLogOut).toHaveBeenCalledOnce()
  })

  it('says what deleting removes before the password is asked (FR-17)', () => {
    setup()

    expect(screen.getByRole('region', { name: 'Delete account' })).toHaveTextContent(
      'Your account and all your routes are deleted. This cannot be undone.',
    )
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')
  })

  it('deletes the account after the password is confirmed (FR-17)', async () => {
    const { submit, onDeleted, user } = setup()

    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    expect(submit).toHaveBeenCalledExactlyOnceWith('correct horse battery')
    expect(onDeleted).toHaveBeenCalledOnce()
  })

  it('keeps the account and names a wrong password', async () => {
    const { onDeleted, user } = setup(
      vi.fn<DeleteSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: { password: 'Password is incorrect' },
      }),
    )

    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    expect(await screen.findByText('Password is incorrect')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toHaveAttribute('aria-invalid', 'true')
    expect(onDeleted).not.toHaveBeenCalled()
  })

  it("shows the API's message, e.g. for an administrator (BR-08)", async () => {
    const { user } = setup(
      vi.fn<DeleteSubmit>().mockResolvedValue({
        ok: false,
        fieldErrors: {},
        message: 'Administrator accounts are removed with the setup command, not through the app',
      }),
    )

    await user.type(screen.getByLabelText('Password'), 'x')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('setup command')
  })

  it('sends the deletion once and shows a plain message when sending fails', async () => {
    let fail: (error: Error) => void = () => {}
    const submit = vi
      .fn<DeleteSubmit>()
      .mockImplementation(() => new Promise((_, reject) => (fail = reject)))
    const { user } = setup(submit)

    await user.type(screen.getByLabelText('Password'), 'x')
    const button = screen.getByRole('button', { name: 'Delete my account' })
    const form = button.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    await vi.waitFor(() => expect(button).toBeDisabled())

    expect(submit).toHaveBeenCalledTimes(1)
    fail(new Error('unexpected'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
  })
})
