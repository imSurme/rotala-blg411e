/** What the frontend's API calls share (WBS-2.3, WBS-3.2, WBS-9.2). */

export const CONNECTION_FAILED = 'Rotala could not be reached. Check your connection and try again.'
export const SOMETHING_WENT_WRONG = 'Something went wrong. Please try again.'

/**
 * Sends a request to the API, with a JSON body when one is given and the access token when there
 * is one. Returns null when the API cannot be reached, so callers never handle a thrown error.
 */
export async function request(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  url: string,
  { body, token = null }: { body?: unknown; token?: string | null } = {},
): Promise<Response | null> {
  const headers = new Headers()
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  try {
    const response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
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
