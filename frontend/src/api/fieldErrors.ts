import type { FieldErrors } from '@/trip/types'

/**
 * Reads the API's 422 body, `{"detail": [{"type", "loc", "msg"}]}` (Q-47), into one message per
 * top-level body field, so the form can show each message next to its field. Implements FR-20.
 */
export function fieldErrorsFrom422(body: unknown): FieldErrors {
  const errors: FieldErrors = {}
  const detail = (body as { detail?: unknown } | null)?.detail
  if (!Array.isArray(detail)) return errors

  for (const error of detail) {
    const loc: unknown = error?.loc
    if (!Array.isArray(loc) || loc[0] !== 'body' || typeof loc[1] !== 'string') continue
    if (typeof error.msg === 'string' && !(loc[1] in errors)) errors[loc[1]] = error.msg
  }
  return errors
}

/** The error `type`s of a 422 body, e.g. `email_taken`, for answers the page treats specially. */
export function errorTypes(body: unknown): string[] {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (!Array.isArray(detail)) return []
  return detail
    .map((error) => error?.type)
    .filter((type): type is string => typeof type === 'string')
}
