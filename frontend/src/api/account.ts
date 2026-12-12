import type { PostBody } from '@/api/contract'
import { fieldErrorsFrom422 } from '@/api/fieldErrors'
import {
  CONNECTION_FAILED,
  SOMETHING_WENT_WRONG,
  detailMessage,
  postJson,
  readJson,
} from '@/api/http'
import type { SubmitResult } from '@/trip/types'

const DELETE_URL = '/api/v1/account/delete'

/**
 * Deletes the caller's account after the password is confirmed (`POST /api/v1/account/delete`,
 * contract in #22). A wrong password is named next to the field (422); an administrator account
 * (403) and too many wrong passwords (429) get the API's message. Only 204 is a deletion, so an
 * unexpected success code is never shown as one. Implements FR-17.
 */
export async function deleteAccount(password: string, token: string | null): Promise<SubmitResult> {
  const confirmation: PostBody<typeof DELETE_URL> = { password }
  const response = await postJson(DELETE_URL, confirmation, token)
  if (!response) return { ok: false, fieldErrors: {}, message: CONNECTION_FAILED }
  if (response.status === 204) return { ok: true }
  if (response.status === 401) return { ok: false, fieldErrors: {}, loginNeeded: true }

  const body = await readJson(response)
  if (response.status === 422) return { ok: false, fieldErrors: fieldErrorsFrom422(body) }
  if (response.ok) return { ok: false, fieldErrors: {}, message: SOMETHING_WENT_WRONG }
  return { ok: false, fieldErrors: {}, message: detailMessage(body) }
}
