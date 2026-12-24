/** What the frontend's API calls share (WBS-2.3, WBS-3.2, WBS-9.2). */
import { en } from '@/i18n/en'

// Messages are kept in English and shown with `messageText` (#175).
export const CONNECTION_FAILED = en.messages.connectionFailed
export const SOMETHING_WENT_WRONG = en.messages.somethingWentWrong

/**
 * The address of an API path such as `/api/v1/auth/login`. A build with `VITE_API_BASE_URL`
 * (staging, in render.yaml) calls the API there directly, so the API sees each user's own address
 * for login throttling (Q-50, NFR-11) and allows the call by its origin (NFR-10). Without it the
 * path stays on the page's own origin, where Vite forwards `/api` to the backend in development.
 */
export function apiUrl(path: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')
  return `${base}${path}`
}

/**
 * Sends a request to the API, with a JSON body when one is given and the access token when there
 * is one. Returns null when the API cannot be reached or `signal` aborted the request, so callers
 * never handle a thrown error.
 */
export async function request(
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  url: string,
  {
    body,
    token = null,
    signal,
  }: { body?: unknown; token?: string | null; signal?: AbortSignal } = {},
): Promise<Response | null> {
  const headers = new Headers()
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  try {
    const response = await fetch(apiUrl(url), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
    return response instanceof Response ? response : null
  } catch {
    return null
  }
}

/** POSTs a JSON body; see `request`. */
export function postJson(
  url: string,
  body: unknown,
  token: string | null = null,
): Promise<Response | null> {
  return request('POST', url, { body, token })
}

/** The answer's JSON body, or null when it has none or cannot be read. */
export async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json()
  } catch {
    return null
  }
}

/** The API's `detail` when it is a readable message, otherwise the plain message. */
export function detailMessage(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  return typeof detail === 'string' && detail.trim() ? detail : SOMETHING_WENT_WRONG
}
