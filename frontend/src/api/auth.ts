import { errorTypes, fieldErrorsFrom422 } from '@/api/fieldErrors'
import { SOMETHING_WENT_WRONG, detailMessage, postJson, readJson } from '@/api/http'
import { userIdFromToken } from '@/auth/session'
import type { FieldErrors } from '@/trip/types'

export type AuthResult =
  | { ok: true; token: string; expiresIn: number }
  | {
      ok: false
      fieldErrors: FieldErrors
      message?: string
      /** The address already has an account (`email_taken`): the page offers a login (UC-01 A1). */
      emailTaken?: boolean
      /** The API cannot be reached or fails: logging in or registering is not possible now (E1). */
      unavailable?: boolean
    }

/**
 * Sends an e-mail address and a password to the login or registration endpoint (contract in #22)
 * and turns the answer into what the page shows: the token, the API's message next to each
 * invalid field (422), the API's own message (401, 429), or that the service is unavailable.
 * A token is accepted only if it names an account, because the session is kept per account.
 */
async function authenticate(path: string, email: string, password: string): Promise<AuthResult> {
  const response = await postJson(`/api/v1/auth/${path}`, { email, password })
  if (!response || response.status >= 500) return { ok: false, fieldErrors: {}, unavailable: true }

  const body = await readJson(response)
  if (response.ok) {
    const { access_token: token, expires_in: expiresIn } =
      (body as { access_token?: unknown; expires_in?: unknown } | null) ?? {}
    if (typeof token === 'string' && userIdFromToken(token) && typeof expiresIn === 'number') {
      return { ok: true, token, expiresIn }
    }
    return { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
  }
  if (response.status === 422) {
    const fieldErrors = fieldErrorsFrom422(body)
    return errorTypes(body).includes('email_taken')
      ? { ok: false, fieldErrors, emailTaken: true }
      : { ok: false, fieldErrors }
  }
  return { ok: false, fieldErrors: {}, message: detailMessage(body) }
}

/** Implements FR-11 and FR-12; NFR-11 shows the API's waiting time. */
export function logIn(email: string, password: string): Promise<AuthResult> {
  return authenticate('login', email, password)
}

/** Implements FR-08 and FR-10: a new account is logged in at once. */
export function register(email: string, password: string): Promise<AuthResult> {
  return authenticate('register', email, password)
}
