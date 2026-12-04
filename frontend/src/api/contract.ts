/**
 * Checks, at type-check time, that the trip form offers exactly the values the API accepts
 * (WBS-10.2, #99, R-05). The option lists stay in `@/trip/types`; the API's values come from the
 * generated `schema.d.ts`. `npm run typecheck` fails when either side adds, removes or renames a
 * value; its error, "Type 'false' does not satisfy the constraint 'true'", points at the line of
 * the list that differs. Nothing in this file runs.
 */
import type { components } from '@/api/schema'
import type { BudgetLevel, Interest, Pace, VisitorType } from '@/trip/types'

type ApiTripRequest = components['schemas']['TripRequest']

/** `true` only when A and B hold the same values. */
type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false
type Expect<T extends true> = T

export type TripOptionsMatchTheApi = [
  Expect<Same<BudgetLevel, ApiTripRequest['budget_level']>>,
  Expect<Same<Pace, ApiTripRequest['pace']>>,
  Expect<Same<VisitorType, ApiTripRequest['visitor_type']>>,
  Expect<Same<Interest, ApiTripRequest['interests'][number]>>,
]
