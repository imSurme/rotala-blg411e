import type { components } from '@/api/schema'
export type Accommodation = components['schemas']['Accommodation']
/**
 * Trip request as the form sends it. Field names follow the `routes` table (DatabaseSchema §3.3);
 * the final names are agreed with the trip request API in issue #41 (WBS-3.1).
 */

/** The options the form offers; their names are in `@/i18n`. */
export const BUDGET_LEVELS = ['economy', 'mid_range', 'high'] as const

export const PACES = ['relaxed', 'normal', 'intensive'] as const

export const VISITOR_TYPES = ['foreign', 'citizen'] as const

export const TRANSPORT_MODES = ['driving', 'transit'] as const

/** The eight place categories (DatabaseSchema §3.1, category codes v0.2). */
export const INTERESTS = [
  'museum',
  'palace',
  'historic',
  'place_of_worship',
  'viewpoint',
  'park',
  'market',
  'attraction',
] as const

export type BudgetLevel = (typeof BUDGET_LEVELS)[number]
export type Pace = (typeof PACES)[number]
export type VisitorType = (typeof VISITOR_TYPES)[number]
export type TransportMode = (typeof TRANSPORT_MODES)[number]
export type Interest = (typeof INTERESTS)[number]

export interface TripRequest {
  /** ISO date, YYYY-MM-DD. */
  start_date: string
  day_count: number | null
  /** Turkish lira as entered; sent as a string so the API reads it as a Decimal (NFR-28). */
  budget_try: string
  budget_level: BudgetLevel | ''
  pace: Pace | ''
  visitor_type: VisitorType
  transport_mode: TransportMode
  interests: Interest[]
  accommodation?: Accommodation
  /** Places the route must keep, e.g. favorites (CR-19). */
  required_place_ids?: number[]
}

/** The API takes at most this many `required_place_ids`. */
export const MAX_TRIP_PLACES = 10

/** A place the traveler put into the new trip (CR-19). */
export interface TripPlace {
  place_id: number
  name: string
  name_en: string | null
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
