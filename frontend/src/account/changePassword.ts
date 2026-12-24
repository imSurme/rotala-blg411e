import type { PostBody } from '@/api/contract'
import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import {
  CONNECTION_FAILED,
  SOMETHING_WENT_WRONG,
  detailMessage,
  postJson,
  readJson,
} from '@/api/http'
import type { components } from '@/api/schema'
import {
  currentSession,
  endSessionOf,
  refreshSession,
  renewSession,
  saveSession,
  userIdFromToken,
} from '@/auth/session'
import type { SubmitResult } from '@/trip/types'

const URL = '/api/v1/account/password'
type TokenAnswer = Partial<components['schemas']['TokenResponse']> | null
type Answer = SubmitResult & { token?: string; expiresIn?: number }

async function send(body: PostBody<typeof URL>, token: string | null): Promise<Answer> {
  const response = await postJson(URL, body, token)
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }
  if (response.status === 401) return { ok: false, fieldErrors: {}, loginNeeded: true }
  const answer = await readJson(response)
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(answer) }
  if (!response.ok) return { ok: false, fieldErrors: {}, message: detailMessage(answer) }
  const { access_token: fresh, expires_in: expiresIn } = (answer as TokenAnswer) ?? {}
  if (typeof fresh !== 'string' || !userIdFromToken(fresh) || typeof expiresIn !== 'number') {
    return { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
  }
  return { ok: true, token: fresh, expiresIn }
}

/**
 * Changes the password of `owner`, the account the page shows, and keeps this browser logged in
 * with the new token; the API rejects every older one. Nothing is sent when another tab has logged
 * in as somebody else, and a late answer never replaces a newer login (NFR-15).
 * Implements CR-19, NFR-08 and NFR-09.
 */
export async function changePassword(
  owner: string,
  current_password: string,
  new_password: string,
): Promise<SubmitResult> {
  const session = currentSession()
  if (session?.userId !== owner) {
    refreshSession()
    return { ok: false, fieldErrors: {}, loginNeeded: true }
  }
  return renewSession(async () => {
    const result = await send({ current_password, new_password }, session.token)
    if (!result.ok && result.loginNeeded) endSessionOf(session)
    if (
      result.ok &&
      result.token &&
      result.expiresIn &&
      currentSession()?.userId === session.userId
    ) {
      saveSession(result.token, result.expiresIn, session.email)
    }
    return result
  })
}
