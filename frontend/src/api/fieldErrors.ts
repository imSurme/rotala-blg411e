import type { components } from '@/api/schema'
import type { FieldErrors } from '@/trip/types'

/**
 * A 422 body and its entries as the API's schema describes them (generated `schema.d.ts`, #99).
 * In a real answer any part may still be missing or of another type, so each one is checked.
 */
type ValidationErrorBody = Partial<components['schemas']['HTTPValidationError']> | null
type ValidationError = Partial<components['schemas']['ValidationError']> | null

/** The entries of a 422 body, `{"detail": [...]}`, or null when it has none. */
function validationErrors(body: unknown): ValidationError[] | null {
  const detail: unknown = (body as ValidationErrorBody)?.detail
  return Array.isArray(detail) ? detail : null
}

/**
 * Reads the API's 422 body, `{"detail": [{"type", "loc", "msg"}]}` (Q-47), into one message per
 * top-level body field, so the form can show each message next to its field. Implements FR-20.
 */
export function fieldErrorsFrom422(body: unknown): FieldErrors {
  const errors: FieldErrors = {}
  for (const error of validationErrors(body) ?? []) {
    const loc: unknown = error?.loc
    if (!Array.isArray(loc) || loc[0] !== 'body' || typeof loc[1] !== 'string') continue
    if (typeof error?.msg === 'string' && !(loc[1] in errors)) errors[loc[1]] = error.msg
  }
  return errors
}

/** The error `type`s of a 422 body, e.g. `email_taken`, for answers the page treats specially. */
export function errorTypes(body: unknown): string[] {
  return (validationErrors(body) ?? [])
    .map((error) => error?.type)
    .filter((type): type is string => typeof type === 'string')
}
