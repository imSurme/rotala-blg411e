/**
 * The API's contract at type-check time, from the generated `schema.d.ts` (WBS-10.2, #99, R-05;
 * NFR-23: the frontend is built against the API's description). Nothing in this file runs.
 */
import type { paths } from '@/api/schema'
import type { BudgetLevel, Interest, Pace, VisitorType } from '@/trip/types'

type JsonPost<Body> = { post: { requestBody: { content: { 'application/json': Body } } } }

/** The API's paths where `POST` takes a JSON body that the API describes. */
type PostPath = {
  [Path in keyof paths]: paths[Path] extends JsonPost<infer Body>
    ? unknown extends Body // a body without a schema would accept anything
      ? never
      : Path
    : never
}[keyof paths]

/**
 * The JSON body that `POST` on a path of the API takes. It comes from the endpoint, not from a
 * schema's name, so `npm run typecheck` also fails when the path or the method changes, or when
 * the endpoint takes a body that the frontend's does not fit.
 */
export type PostBody<Path extends PostPath> =
  paths[Path] extends JsonPost<infer Body> ? Body : never

type ApiTripRequest = PostBody<'/api/v1/routes'>

/** `true` only when A and B hold the same values. */
type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false
type Expect<T extends true> = T

/**
 * The trip form offers exactly the values the API accepts. The option lists stay in
 * `@/trip/types`. `npm run typecheck` fails when either side adds, removes or renames a value; its
 * error, "Type 'false' does not satisfy the constraint 'true'", points at the line of the list
 * that differs.
 */
export type TripOptionsMatchTheApi = [
  Expect<Same<BudgetLevel, ApiTripRequest['budget_level']>>,
  Expect<Same<Pace, ApiTripRequest['pace']>>,
  Expect<Same<VisitorType, ApiTripRequest['visitor_type']>>,
  Expect<Same<Interest, ApiTripRequest['interests'][number]>>,
]
