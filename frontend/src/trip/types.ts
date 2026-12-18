import type { components } from '@/api/schema'
export type Accommodation = components['schemas']['Accommodation']
/**
 * Trip request as the form sends it. Field names follow the `routes` table (DatabaseSchema §3.3);
 * the final names are agreed with the trip request API in issue #41 (WBS-3.1).
 */

export const BUDGET_LEVELS = [
  { value: 'economy', label: 'Economy' },
  { value: 'mid_range', label: 'Mid-range' },
  { value: 'high', label: 'High' },
] as const

export const PACES = [
  { value: 'relaxed', label: 'Relaxed' },
  { value: 'normal', label: 'Normal' },
  { value: 'intensive', label: 'Intensive' },
] as const

export const VISITOR_TYPES = [
  { value: 'foreign', label: 'Foreign visitor' },
  { value: 'citizen', label: 'Turkish citizen' },
] as const

/** The eight place categories (DatabaseSchema §3.1, category codes v0.2). */
export const INTERESTS = [
  { value: 'museum', label: 'Museums' },
  { value: 'palace', label: 'Palaces' },
  { value: 'historic', label: 'Historic sites' },
  { value: 'place_of_worship', label: 'Places of worship' },
  { value: 'viewpoint', label: 'Viewpoints' },
  { value: 'park', label: 'Parks' },
  { value: 'market', label: 'Markets' },
  { value: 'attraction', label: 'Other attractions' },
] as const

export type BudgetLevel = (typeof BUDGET_LEVELS)[number]['value']
export type Pace = (typeof PACES)[number]['value']
export type VisitorType = (typeof VISITOR_TYPES)[number]['value']
export type Interest = (typeof INTERESTS)[number]['value']

export interface TripRequest {
  /** ISO date, YYYY-MM-DD. */
  start_date: string
  day_count: number | null
  /** Turkish lira as entered; sent as a string so the API reads it as a Decimal (NFR-28). */
  budget_try: string
  budget_level: BudgetLevel | ''
  pace: Pace | ''
  visitor_type: VisitorType
  interests: Interest[]
  accommodation?: Accommodation
}

/** Message per invalid field, keyed by the API's field name. */
export type FieldErrors = Partial<Record<string, string>>

export type SubmitResult =
  | {
      ok: true
      /** The draft the API created for a trip request (201 of POST /api/v1/routes, FR-27). */
      routeId?: string | null
    }
  | {
      ok: false
      fieldErrors: FieldErrors
      message?: string
      /** The access token is missing or expired (HTTP 401); the app asks for a login (FR-14). */
      loginNeeded?: boolean
      /** The route was changed elsewhere (HTTP 409): reload before changing it (FR-63). */
      conflict?: boolean
      /** The route no longer exists, e.g. it was deleted in another tab (HTTP 404): reload. */
      notFound?: boolean
    }
