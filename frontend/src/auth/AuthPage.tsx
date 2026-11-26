import { WarningCircleIcon } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent } from 'react'

import type { AuthResult } from '@/api/auth'
import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { FieldErrors } from '@/trip/types'

export type AuthMode = 'login' | 'register'
export type AuthSubmit = (mode: AuthMode, email: string, password: string) => Promise<AuthResult>

interface AuthPageProps {
  submit: AuthSubmit
  /** The e-mail address is passed as the API stores it, in lower case. */
  onAuthenticated: (token: string, expiresIn: number, email: string) => void
  /** Why the login is needed, e.g. after the session ended (UC-02 A3). */
  notice?: string
}

const FIELDS = new Set(['email', 'password'])

/**
 * UI-01: log in or register with an e-mail address and a password. A registration logs the guest
 * in at once. Messages come from the API and are shown next to their field; one message covers a
 * wrong address or password. Implements FR-08, FR-10 to FR-12, NFR-08 (paste allowed), NFR-16
 * (privacy notice) and US-07.
 */
export function AuthPage({ submit, onAuthenticated, notice }: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string>()
  const [sending, setSending] = useState(false)
  const inFlight = useRef(false)
  const registering = mode === 'register'

  function switchTo(next: AuthMode) {
    setMode(next)
    setFieldErrors({})
    setMessage(undefined)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    inFlight.current = true
    setSending(true)
    setMessage(undefined)
    try {
      const result = await submit(mode, email, password)
      if (result.ok) {
        onAuthenticated(result.token, result.expiresIn, email.trim().toLowerCase())
        return
      }
      setFieldErrors(result.fieldErrors)
      const elsewhere = Object.entries(result.fieldErrors).find(([field]) => !FIELDS.has(field))
      const shown = Object.keys(result.fieldErrors).some((field) => FIELDS.has(field))
      setMessage(result.message ?? elsewhere?.[1] ?? (shown ? undefined : SOMETHING_WENT_WRONG))
    } catch {
      setFieldErrors({})
      setMessage(SOMETHING_WENT_WRONG)
    } finally {
      inFlight.current = false
      setSending(false)
    }
  }

  const describedBy = (...ids: (string | false | undefined)[]) =>
    ids.filter(Boolean).join(' ') || undefined

  return (
    <main className="page auth">
      <div className="auth-card">
        <h1>{registering ? 'Create your account' : 'Welcome back'}</h1>
        <p className="auth-lead">Log in to plan and keep your Istanbul trips.</p>
        {notice && (
          <p role="status" className="auth-notice">
            {notice}
          </p>
        )}

        <div className="tabs" role="tablist" aria-label="Account">
          <button
            type="button"
            role="tab"
            id="tab-login"
            aria-selected={!registering}
            aria-controls="auth-form"
            className="tab"
            onClick={() => switchTo('login')}
          >
            Log in
          </button>
          <button
            type="button"
            role="tab"
            id="tab-register"
            aria-selected={registering}
            aria-controls="auth-form"
            className="tab"
            onClick={() => switchTo('register')}
          >
            Register
          </button>
        </div>

        <form
          id="auth-form"
          role="tabpanel"
          aria-labelledby={registering ? 'tab-register' : 'tab-login'}
          className="auth-form"
          onSubmit={handleSubmit}
          noValidate
        >
          <div className="field">
            <label htmlFor="email">E-mail address</label>
            <input
              id="email"
              className="input"
              type="email"
              autoComplete="email"
              inputMode="email"
              value={email}
              aria-invalid={!!fieldErrors.email}
              aria-describedby={describedBy(fieldErrors.email && 'email-error')}
              onChange={(e) => setEmail(e.target.value)}
            />
            <FieldMessage id="email-error" text={fieldErrors.email} />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              className="input"
              type="password"
              autoComplete={registering ? 'new-password' : 'current-password'}
              value={password}
              aria-invalid={!!fieldErrors.password}
              aria-describedby={describedBy(
                registering && 'password-rules',
                fieldErrors.password && 'password-error',
              )}
              onChange={(e) => setPassword(e.target.value)}
            />
            {registering && (
              <p id="password-rules" className="hint">
                8 to 128 characters. Common passwords are not accepted.
              </p>
            )}
            <FieldMessage id="password-error" text={fieldErrors.password} />
          </div>

          {message && (
            <p role="alert" className="form-error">
              {message}
            </p>
          )}

          <button type="submit" className="primary" disabled={sending}>
            {sending && <span className="spinner" aria-hidden="true" />}
            {registering ? 'Create account' : 'Log in'}
          </button>
        </form>

        {registering && <PrivacyNotice />}
      </div>
    </main>
  )
}

function FieldMessage({ id, text }: { id: string; text?: string }) {
  if (!text) return null
  return (
    <p id={id} className="field-error">
      <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
      {text}
    </p>
  )
}

/**
 * The privacy notice of the registration page (NFR-16, KVKK Art. 10). The legal basis is not
 * stated yet: docs/QUESTIONS.md Q-65.
 */
function PrivacyNotice() {
  return (
    <section className="privacy" aria-labelledby="privacy-title">
      <h2 id="privacy-title">Privacy notice</h2>
      <p>
        The Rotala project team (BLG 411E course project, Istanbul Technical University) is the data
        controller. To give you an account and keep your routes, we store your e-mail address, a
        hash of your password, your role, the time of your last login and your routes, including
        where you stay. You enter this data yourself.
      </p>
      <p>
        It is stored on servers in Germany (Render and Neon). Your e-mail address, your account and
        your accommodation are never sent to the AI providers (Google Gemini, Groq); text you type
        as an edit request is, with e-mail addresses and phone numbers masked.
      </p>
      <p>
        Under KVKK Article 11 you can ask what we store about you and have it corrected or deleted.
        You can delete your account and all your routes at any time.
      </p>
    </section>
  )
}
