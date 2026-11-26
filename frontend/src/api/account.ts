import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import { CONNECTION_FAILED, detailMessage, postJson, readJson } from '@/api/http'
import type { SubmitResult } from '@/trip/types'

/**
 * Deletes the caller's account after the password is confirmed (`POST /api/v1/account/delete`,
 * contract in #22). A wrong password is named next to the field (422); an administrator account
 * (403) and too many wrong passwords (429) get the API's message. Implements FR-17.
 */
export async function deleteAccount(password: string, token: string | null): Promise<SubmitResult> {
  const response = await postJson('/api/v1/account/delete', { password }, token)
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }
  if (response.ok) return { ok: true }
  if (response.status === 401) return { ok: false, fieldErrors: {}, loginNeeded: true }

  const body = await readJson(response)
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(body) }
  return { ok: false, fieldErrors: {}, message: detailMessage(body) }
}
