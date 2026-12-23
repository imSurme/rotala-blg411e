import { WarningCircleIcon } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import { messageText, useTexts } from '@/i18n'
import type { FieldErrors, SubmitResult } from '@/trip/types'

/** Deletes the account of the current session; the app ends the session when it succeeds. */
export type DeleteSubmit = (password: string) => Promise<SubmitResult>

interface AccountPageProps {
  /** The address of the current session. The app remounts the page when the account changes. */
  email: string
  submitDeletion: DeleteSubmit
  onLogOut: () => void
  /** The sections about the traveler's trips and data (CR-19). */
  children?: ReactNode
}

/**
 * UI-08: who is logged in, "Log out", the sections given as `children`, and, last, deleting the
 * account after the password is confirmed.
 * A wrong password is named next to the field and deletes nothing; an administrator account
 * (BR-08) and too many attempts (NFR-11) get the API's message. Implements FR-13 and FR-17.
 */
export function AccountPage({ email, submitDeletion, onLogOut, children }: AccountPageProps) {
  const t = useTexts()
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
      // A deletion or an ended session takes the app to the login page.
      if (result.ok || result.loginNeeded) return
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
    <main className="page account-page">
      <div className="account-head">
        <div>
          <h1>{t.common.account}</h1>
          <div className="account-who">
            <span className="hint">{t.account.loggedInAs}</span>
            <strong>{email}</strong>
          </div>
        </div>
        <button type="button" className="secondary" onClick={onLogOut}>
          {t.account.logOut}
        </button>
      </div>

      <div className="account-grid">
        {children}
        <section className="danger-zone" aria-labelledby="delete-title">
          <h2 id="delete-title">{t.account.deleteTitle}</h2>
          <p className="hint">{t.account.deleteHint}</p>
          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="field">
              <label htmlFor="delete-password">{t.common.password}</label>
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
                  {messageText(fieldErrors.password)}
                </p>
              )}
            </div>
            {message && (
              <p role="alert" className="form-error">
                {messageText(message)}
              </p>
            )}
            <button type="submit" className="danger" disabled={sending}>
              {t.account.deleteAction}
            </button>
          </form>
        </section>
      </div>
    </main>
  )
}
