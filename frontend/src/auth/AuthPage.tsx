import { WarningCircleIcon } from '@phosphor-icons/react'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'

import type { AuthResult } from '@/api/auth'
import { SOMETHING_WENT_WRONG } from '@/api/http'
import type { FieldErrors } from '@/trip/types'

export type AuthMode = 'login' | 'register'
export type AuthSubmit = (mode: AuthMode, email: string, password: string) => Promise<AuthResult>

interface AuthPageProps {
  submit: AuthSubmit
  /** The e-mail address is passed as the API stores it, in lower case. */
  onAuthenticated: (token: string, expiresIn: number, email: string, mode: AuthMode) => void
  /** Why the login is needed, e.g. after the session ended (UC-02 A3). */
  notice?: string
}

const COPY: Record<AuthMode, { title: string; lead: string; action: string; unavailable: string }> =
  {
    login: {
      title: 'Welcome back',
      lead: 'Log in to plan and keep your Istanbul trips.',
      action: 'Log in',
      unavailable: 'Logging in is not possible right now. Please try again later.',
    },
    register: {
      title: 'Create your account',
      lead: 'Create an account to plan and keep your Istanbul trips.',
      action: 'Create account',
      unavailable: 'Registration is not possible right now. Please try again later.',
    },
  }

/**
 * UI-01: log in or register with an e-mail address and a password. A registration logs the guest
 * in at once. The API's messages are shown next to their field and the focus moves to the first
 * one; a wrong address or password gets one message; an address that already has an account
 * offers a login with it. Implements FR-08, FR-10 to FR-12, NFR-08 (paste allowed), NFR-16
 * (privacy notice), UC-01 A1 and E1, UC-02 E1 and US-07.
 */
export function AuthPage({ submit, onAuthenticated, notice }: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [failure, setFailure] = useState<Failure>(NO_FAILURE)
  const [sending, setSending] = useState(false)
  const inFlight = useRef(false)
  const emailInput = useRef<HTMLInputElement>(null)
  const passwordInput = useRef<HTMLInputElement>(null)
  const copy = COPY[mode]
  const registering = mode === 'register'
  const { fieldErrors } = failure

  function switchTo(next: AuthMode) {
    setMode(next)
    setFailure(NO_FAILURE)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    inFlight.current = true
    setSending(true)
    setFailure(NO_FAILURE)
    try {
      const result = await submit(mode, email, password)
      if (result.ok) {
        onAuthenticated(result.token, result.expiresIn, email.trim().toLowerCase(), mode)
        return
      }
      const next = failureOf(result, copy.unavailable)
      setFailure(next)
      if (next.fieldErrors.email) emailInput.current?.focus()
      else if (next.fieldErrors.password) passwordInput.current?.focus()
    } catch {
      setFailure({ ...NO_FAILURE, message: SOMETHING_WENT_WRONG })
    } finally {
      inFlight.current = false
      setSending(false)
    }
  }

  return (
    <main className="page auth">
      <div className="auth-card">
        <h1>{copy.title}</h1>
        <p className="auth-lead">{copy.lead}</p>
        {notice && (
          <p role="status" className="auth-notice">
            {notice}
          </p>
        )}

        <div className="tabs" role="tablist" aria-label="Account">
          {(['login', 'register'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              id={`tab-${tab}`}
              aria-selected={mode === tab}
              aria-controls="auth-form"
              className="tab"
              disabled={sending}
              onClick={() => switchTo(tab)}
            >
              {tab === 'login' ? 'Log in' : 'Register'}
            </button>
          ))}
        </div>

        <form
          id="auth-form"
          role="tabpanel"
          aria-labelledby={`tab-${mode}`}
          className="auth-form"
          onSubmit={handleSubmit}
          noValidate
        >
          <div className="field">
            <label htmlFor="email">E-mail address</label>
            <input
              ref={emailInput}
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
            <FieldMessage id="email-error" text={fieldErrors.email}>
              {failure.emailTaken && (
                <button type="button" className="inline-link" onClick={() => switchTo('login')}>
                  Log in with this address
                </button>
              )}
            </FieldMessage>
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              ref={passwordInput}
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

          {failure.message && (
            <p role="alert" className="form-error">
              {failure.message}
            </p>
          )}

          <button type="submit" className="primary" disabled={sending}>
            {sending && <span className="spinner" aria-hidden="true" />}
            {copy.action}
          </button>
        </form>

        {registering && <PrivacyNotice />}
      </div>
    </main>
  )
}

/** What a refused request leaves on the page. */
interface Failure {
  fieldErrors: FieldErrors
  message?: string
  emailTaken: boolean
}

const NO_FAILURE: Failure = { fieldErrors: {}, emailTaken: false }
const FIELDS = new Set(['email', 'password'])

/**
 * The page's view of a refusal: the fields' messages and one message above the button, which is
 * the unavailable text, the API's message, the message of a field the page has no control for,
 * or a plain message when nothing else would be shown.
 */
function failureOf(result: Extract<AuthResult, { ok: false }>, unavailable: string): Failure {
  const entries = Object.entries(result.fieldErrors).filter(([, text]) => text)
  const elsewhere = entries.find(([field]) => !FIELDS.has(field))?.[1]
  const shownByField = entries.some(([field]) => FIELDS.has(field))
  const message = result.unavailable
    ? unavailable
    : (result.message ?? elsewhere ?? (shownByField ? undefined : SOMETHING_WENT_WRONG))
  return { fieldErrors: result.fieldErrors, message, emailTaken: !!result.emailTaken }
}

function describedBy(...ids: (string | false | undefined)[]): string | undefined {
  return ids.filter(Boolean).join(' ') || undefined
}

function FieldMessage({ id, text, children }: { id: string; text?: string; children?: ReactNode }) {
  if (!text) return null
  return (
    <p id={id} className="field-error">
      <WarningCircleIcon size={18} weight="fill" aria-hidden="true" />
      <span>
        {text} {children}
      </span>
    </p>
  )
}

/**
 * The privacy notice of the registration page (NFR-16, KVKK Art. 10). The legal basis is not
 * stated yet: docs/QUESTIONS.md Q-70.
 */
function PrivacyNotice() {
  return (
    <section className="privacy" aria-labelledby="privacy-title">
      <h2 id="privacy-title">Privacy notice</h2>
      <p>
        The Rotala project team (BLG 411E course project, Istanbul Technical University) is the data
        controller. To give you an account and keep your routes, we store the e-mail address and the
        routes you enter, including where you stay, a hash of your password (never the password
        itself), your role and the time of your last login.
      </p>
      <p>
        This data is stored on servers in Germany (Render and Neon). Your e-mail address, your
        account and your accommodation are never sent to the AI providers (Google Gemini, Groq);
        text you type as an edit request is, with e-mail addresses and phone numbers masked.
      </p>
      <p>
        Under KVKK Article 11 you can ask what we store about you and have it corrected or deleted.
        You can delete your account and all your routes at any time under Account, with your
        password.
      </p>
    </section>
  )
}
