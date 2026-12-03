/** Shared steps of the end-to-end tests (WBS-10.2, #103). */
import AxeBuilder from '@axe-core/playwright'
import { expect, type APIRequestContext, type Page } from '@playwright/test'

export const PASSWORD = 'correct horse battery staple'

/** A new traveler account through the API, so each run starts from a fresh account. */
export async function newTraveler(request: APIRequestContext): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post('/api/v1/auth/register', {
    data: { email, password: PASSWORD },
  })
  expect(response.status(), await response.text()).toBe(201)
  return email
}

/** A date in Istanbul time, `days` after today, as `YYYY-MM-DD`. */
export function istanbulDate(days: number): string {
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Europe/Istanbul' })
  const date = new Date(`${today}T12:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** Logs in on the login page and opens the trip form. */
export async function logIn(page: Page, email: string): Promise<void> {
  await page.goto('/')
  await page.getByLabel('E-mail address').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  // After #106 a login opens "My routes"; the trip form is one click away.
  const planTrip = page.getByRole('button', { name: 'Plan a trip' })
  if (await planTrip.isVisible().catch(() => false)) await planTrip.click()
  await expect(page.getByLabel('Start date')).toBeVisible()
}

/**
 * Fails on serious or critical axe violations of WCAG 2.2 A and AA, which include NFR-20's text
 * contrast (4.5:1, `color-contrast`) and target size (24 × 24 px, `target-size`).
 */
export async function expectNoSeriousA11yViolations(page: Page, where: string): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze()
  const serious = results.violations.filter(
    (v) => v.impact === 'serious' || v.impact === 'critical',
  )
  const report = serious.map(
    (v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`,
  )
  expect(report, `${where}: serious or critical axe violations`).toEqual([])
  const checked = [...results.passes, ...results.violations, ...results.incomplete].map((r) => r.id)
  expect(checked, `${where}: the contrast and target-size rules ran`).toEqual(
    expect.arrayContaining(['color-contrast', 'target-size']),
  )
}
