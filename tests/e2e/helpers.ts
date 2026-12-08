/** Shared steps of the end-to-end tests (WBS-10.2, #103). */
import AxeBuilder from '@axe-core/playwright'
import { test as base, expect, type Page } from '@playwright/test'

export const PASSWORD = 'correct horse battery staple'

export interface Traveler {
  email: string
  token: string
}

/**
 * The tests with a `traveler`: a new account registered through the API before each test, so
 * the runs do not depend on each other, and deleted through the API afterwards (FR-17), so a run
 * against a shared database, such as staging, leaves no accounts behind.
 */
export const test = base.extend<{ traveler: Traveler }>({
  traveler: async ({ request }, use) => {
    const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
    const registered = await request.post('/api/v1/auth/register', {
      data: { email, password: PASSWORD },
    })
    expect(registered.status(), await registered.text()).toBe(201)
    const { access_token: token } = (await registered.json()) as { access_token: string }

    await use({ email, token })

    const deleted = await request.post('/api/v1/account/delete', {
      data: { password: PASSWORD },
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(deleted.status(), `deleting ${email}: ${await deleted.text()}`).toBe(204)
  },
})

export { expect }

/** A date in Istanbul time, `days` after today, as `YYYY-MM-DD`. */
export function istanbulDate(days: number): string {
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Europe/Istanbul' })
  const date = new Date(`${today}T12:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/**
 * "Plan a trip" in the header. My routes (#106) has a second one in its empty list, so the
 * header's is named by its navigation.
 */
export const headerPlanTrip = (page: Page) =>
  page.getByRole('navigation', { name: 'Pages' }).getByRole('button', { name: 'Plan a trip' })

/**
 * Waits for the page a login opens: the trip form, or "My routes" (#106), where the header leads
 * to the trip form. `isVisible()` does not wait, so the wait comes first.
 */
export async function waitForLoginPage(page: Page): Promise<'trip form' | 'my routes'> {
  const startDate = page.getByLabel('Start date')
  const planTrip = headerPlanTrip(page)
  await expect(startDate.or(planTrip).first()).toBeVisible()
  return (await startDate.isVisible()) ? 'trip form' : 'my routes'
}

/** Logs in on the login page and opens the trip form. */
export async function logIn(page: Page, email: string): Promise<void> {
  await page.goto('/')
  await page.getByLabel('E-mail address').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  if ((await waitForLoginPage(page)) === 'my routes') await headerPlanTrip(page).click()
  await expect(page.getByLabel('Start date')).toBeVisible()
}

/**
 * The checks of each visited page:
 * - no serious or critical axe violation of WCAG 2.2 A and AA, which include NFR-20's text
 *   contrast (4.5:1, `color-contrast`) and target size (24 × 24 px, `target-size`), and both of
 *   these rules ran;
 * - nodes whose contrast axe could not decide are listed in the report, so a new one is seen;
 * - no horizontal scrolling at the project's width (NFR-19). Playwright scrolls to each element
 *   it uses, so an overflowing page would otherwise pass.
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
  const undecided = results.incomplete
    .filter((r) => r.id === 'color-contrast')
    .flatMap((r) => r.nodes.map((n) => `${n.target.join(' ')}: "${n.html.slice(0, 80)}"`))
  if (undecided.length > 0) {
    test.info().annotations.push({
      type: 'contrast not decided by axe',
      description: `${where}: ${undecided.join('; ')}`,
    })
  }

  const width = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    client: document.documentElement.clientWidth,
  }))
  expect(width.scroll, `${where}: no horizontal scrolling (NFR-19)`).toBeLessThanOrEqual(
    width.client,
  )
}
