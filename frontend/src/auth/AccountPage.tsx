import { WarningCircleIcon } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { FieldErrors, SubmitResult } from '@/trip/types'

export type DeleteSubmit = (password: string) => Promise<SubmitResult>

interface AccountPageProps {
  email: string | null
  submitDeletion: DeleteSubmit
  onLogOut: () => void
  onDeleted: () => void
}

/**
 * UI-08: who is logged in, "Log out", and deleting the account after the password is confirmed.
 * Implements FR-13 and FR-17; an administrator gets the API's message (BR-08).
 */
export function AccountPage({ email, submitDeletion, onLogOut, onDeleted }: AccountPageProps) {
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [sending, setSending] = useState(false)
  const inFlight = useRef(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    inFlight.current = true
    setSending(true)
    setMessage(undefined)
    try {
      const result = await submitDeletion(password)
      if (result.ok) {
        onDeleted()
        return
      }
      if (result.loginNeeded) return // the app asks for a new login
      setFieldErrors(result.fieldErrors)
      setMessage(result.message ?? (result.fieldErrors.password ? undefined : SOMETHING_WENT_WRONG))
    } catch {
      setFieldErrors({})
      setMessage(SOMETHING_WENT_WRONG)
    } finally {
      inFlight.current = false
      setSending(false)
    }
  }

  return (
    <main className="page auth">
      <div className="auth-card">
        <h1>Account</h1>
        <div className="account-who">
          <span className="hint">Logged in as</span>
          <strong>{email ?? 'this browser'}</strong>
        </div>
        <button type="button" className="secondary" onClick={onLogOut}>
          Log out
        </button>

        <section className="danger-zone" aria-labelledby="delete-title">
          <h2 id="delete-title">Delete account</h2>
          <p className="hint">
            Your account and all your routes are deleted. This cannot be undone.
          </p>
          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="field">
              <label htmlFor="delete-password">Password</label>
              <input
                id="delete-password"
                className="input"
                type="password"
                autoComplete="current-password"
                value={password}
                aria-invalid={!!fieldErrors.password}
                aria-describedby={fieldErrors.password ? 'delete-password-error' : undefined}
                onChange={(e) => setPassword(e.target.value)}
              />
              {fieldErrors.password && (
                <p id="delete-password-error" className="field-error">
                  <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
                  {fieldErrors.password}
                </p>
              )}
            </div>
            {message && (
              <p role="alert" className="form-error">
                {message}
              </p>
            )}
            <button type="submit" className="danger" disabled={sending}>
              Delete my account
            </button>
          </form>
        </section>
      </div>
    </main>
  )
}
