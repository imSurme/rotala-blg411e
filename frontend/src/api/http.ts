/** What the frontend's API calls share (WBS-2.3, WBS-3.2). */

export const CONNECTION_FAILED = 'Rotala could not be reached. Check your connection and try again.'
export const SOMETHING_WENT_WRONG = 'Something went wrong. Please try again.'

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

/** POSTs a JSON body, with the access token when there is one; null when the API is unreachable. */
export async function postJson(
  url: string,
  body: unknown,
  token: string | null = null,
): Promise<Response | null> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (token) headers.set('Authorization', `Bearer ${token}`)
  try {
    return await fetch(apiUrl(url), {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
    })
  } catch {
    return null
  }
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
