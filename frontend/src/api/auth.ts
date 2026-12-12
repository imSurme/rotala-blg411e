import type { PostBody } from '@/api/contract'
import { errorTypes, fieldErrorsFrom422 } from '@/api/fieldErrors'
import { SOMETHING_WENT_WRONG, detailMessage, postJson, readJson } from '@/api/http'
import type { components } from '@/api/schema'
import { userIdFromToken } from '@/auth/session'
import type { FieldErrors } from '@/trip/types'

type TokenResponse = components['schemas']['TokenResponse']

export type AuthResult =
  | { ok: true; token: TokenResponse['access_token']; expiresIn: TokenResponse['expires_in'] }
  | {
      ok: false
      fieldErrors: FieldErrors
      message?: string
      /** The address already has an account (`email_taken`): the page offers a login (UC-01 A1). */
      emailTaken?: boolean
      /** The API cannot be reached or fails: logging in or registering is not possible now (E1). */
      unavailable?: boolean
    }

type AuthPath = '/api/v1/auth/login' | '/api/v1/auth/register'

/** The token answer as the API's schema describes it; each part is still checked before use. */
type TokenAnswer = Partial<TokenResponse> | null

/**
 * Sends an e-mail address and a password to the login or registration endpoint (contract in #22)
 * and turns the answer into what the page shows: the token, the API's message next to each
 * invalid field (422), the API's own message (401, 429), or that the service is unavailable.
 * A token is accepted only if it names an account, because the session is kept per account.
 */
async function authenticate<Path extends AuthPath>(
  path: Path,
  credentials: PostBody<Path>,
): Promise<AuthResult> {
  const response = await postJson(path, credentials)
  if (!response || response.status >= 500) return { ok: false, fieldErrors: {}, unavailable: true }

  const body = await readJson(response)
  if (response.ok) {
    const { access_token: token, expires_in: expiresIn } = (body as TokenAnswer) ?? {}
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
  return authenticate('/api/v1/auth/login', { email, password })
}

/** Implements FR-08 and FR-10: a new account is logged in at once. */
export function register(email: string, password: string): Promise<AuthResult> {
  return authenticate('/api/v1/auth/register', { email, password })
}
