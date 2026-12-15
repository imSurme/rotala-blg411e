import { apiUrl, request } from '@/api/http'

/** The readiness check: it runs a query, so it wakes the database as well as the API. */
const READY_PATH = '/health/ready'

/**
 * Wakes the deployed API while the traveler reads the page or fills in a form. Render's free plan
 * stops it after 15 minutes without requests and Neon suspends the idle database, so otherwise the
 * first login or registration waits up to a minute for both (NFR-06, risk R-01; WBS-10.4).
 *
 * One request per page load, with no token and no data. The answer is not used: a failure here is
 * not shown, since the traveler's own request reports it. Without an API address of its own
 * (development, Docker Compose) nothing sleeps, so nothing is sent.
 */
export async function wakeApi(): Promise<void> {
  if (apiUrl(READY_PATH) === READY_PATH) return
  await request('GET', READY_PATH)
}
