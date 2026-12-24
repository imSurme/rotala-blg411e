import { WarningCircleIcon } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent } from 'react'

import { SOMETHING_WENT_WRONG } from '@/api/http'
import { messageText, useTexts } from '@/i18n'
import type { FieldErrors } from '@/trip/types'

import { AccountSection } from './AccountSection'
import { changePassword } from './changePassword'

/**
 * Changing the password with the current one. The new password's rules are checked by the API,
 * which names each problem next to its field. Implements FR-76, NFR-08 (paste allowed) and NFR-20.
 */
export function PasswordForm({ owner }: { owner: string }) {
  const t = useTexts()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [changed, setChanged] = useState(false)
  const [sending, setSending] = useState(false)
  const inFlight = useRef(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (inFlight.current) return
    inFlight.current = true
    setSending(true)
    setMessage(undefined)
    setFieldErrors({})
    setChanged(false)
    const result = await changePassword(owner, current, next)
    inFlight.current = false
    setSending(false)
    if (result.ok) {
      setCurrent('')
      setNext('')
      setChanged(true)
      return
    }
    // An ended session takes the app to the login page.
    if (result.loginNeeded) return
    const { current_password, new_password } = result.fieldErrors
    setFieldErrors(result.fieldErrors)
    setMessage(
      result.message ?? (current_password || new_password ? undefined : SOMETHING_WENT_WRONG),
    )
  }

  return (
    <AccountSection id="password" title={t.account.password.title} hint={t.account.password.hint}>
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <PasswordField
          id="current_password"
          label={t.account.password.current}
          autoComplete="current-password"
          value={current}
          error={fieldErrors.current_password}
          onChange={setCurrent}
        />
        <PasswordField
          id="new_password"
          label={t.account.password.next}
          autoComplete="new-password"
          rules={t.auth.passwordRules}
          value={next}
          error={fieldErrors.new_password}
          onChange={setNext}
        />
        {message && (
          <p role="alert" className="form-error">
            {messageText(message)}
          </p>
        )}
        {changed && <p role="status">{t.account.password.changed}</p>}
        <div>
          <button type="submit" className="secondary" disabled={sending || !current || !next}>
            {t.account.password.action}
          </button>
        </div>
      </form>
    </AccountSection>
  )
}

interface PasswordFieldProps {
  id: string
  label: string
  autoComplete: string
  rules?: string
  value: string
  error?: string
  onChange: (value: string) => void
}

function PasswordField({
  id,
  label,
  autoComplete,
  rules,
  value,
  error,
  onChange,
}: PasswordFieldProps) {
  const describedBy = [rules && `${id}-rules`, error && `${id}-error`].filter(Boolean).join(' ')
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        className="input"
        type="password"
        autoComplete={autoComplete}
        value={value}
        aria-invalid={!!error}
        aria-describedby={describedBy || undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {rules && (
        <p id={`${id}-rules`} className="hint">
          {rules}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="field-error">
          <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
          {messageText(error)}
        </p>
      )}
    </div>
  )
}
