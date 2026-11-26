import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import {
  CONNECTION_FAILED,
  SOMETHING_WENT_WRONG,
  detailMessage,
  postJson,
  readJson,
} from '@/api/http'
import type { FieldErrors } from '@/trip/types'

export type AuthResult =
  | { ok: true; token: string; expiresIn: number }
  | { ok: false; fieldErrors: FieldErrors; message?: string }

/**
 * Sends an e-mail address and a password to the login or registration endpoint (contract in #22)
 * and turns the answer into what the page shows: the token, the API's message next to each
 * invalid field (422), or the API's own message (401, 429), else a plain message.
 */
async function authenticate(path: string, email: string, password: string): Promise<AuthResult> {
  const response = await postJson(`/api/v1/auth/${path}`, { email, password })
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }

  const body = await readJson(response)
  if (response.ok) {
    const token = (body as { access_token?: unknown; expires_in?: unknown } | null) ?? {}
    if (typeof token.access_token === 'string' && typeof token.expires_in === 'number') {
      return {
        ok: true,
        token: token.access_token,
        expiresIn: token.expires_in,
      }
    }
    return { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
  }
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(body) }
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
