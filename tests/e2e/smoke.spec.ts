/**
 * Smoke test of the main flow, first step (WBS-10.2, #103): log in, submit a valid trip request,
 * and see the form's validation, at a phone and two desktop widths with axe checks and the
 * horizontal-scrolling check on each page. Tests FR-11, FR-14, FR-18 to FR-20, NFR-19 and NFR-20;
 * SC-05 (trip_request.feature).
 */
import { expect, expectNoSeriousA11yViolations, istanbulDate, logIn, test } from './helpers'

test.describe('main flow, first step', () => {
  test('the login page and the trip form pass axe; a valid request reaches the API', async ({
    page,
    traveler,
  }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
    await expectNoSeriousA11yViolations(page, 'login page')
    await page.getByRole('tab', { name: 'Register' }).click()
    await expectNoSeriousA11yViolations(page, 'register page with the privacy notice')

    await logIn(page, traveler.email)
    await expectNoSeriousA11yViolations(page, 'trip form')

    await page.getByLabel('Start date').fill(istanbulDate(7))
    await page.getByLabel('Number of days').fill('2')
    await page.getByLabel('Budget (TL)').fill('3000')
    await page.getByLabel('Mid-range').check()
    await page.getByLabel('Relaxed').check()
    await page.getByLabel('Museums').check()

    const answer = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/routes') && r.request().method() === 'POST',
    )
    await page.getByRole('button', { name: 'Plan my trip' }).click()
    const response = await answer

    // 201 with a stored draft, or 503 when no route can be planned now (NFR-04): without LLM keys
    // in `docker compose up`, until Rotala's own route (#156) answers instead.
    expect([201, 503]).toContain(response.status())
    expect(response.request().headers()['authorization']).toMatch(/^Bearer /)
    expect(await page.locator('[aria-invalid="true"]').count()).toBe(0)
    if (response.status() === 503) {
      await expect(page.getByRole('alert')).toHaveText(
        'Rotala could not plan a route right now. Please try again in a few minutes.',
      )
    }
  })

  test('invalid fields are named and the entered values stay (FR-19, FR-20, SC-05)', async ({
    page,
    traveler,
  }) => {
    await logIn(page, traveler.email)

    await page.getByLabel('Start date').fill(istanbulDate(-1))
    await page.getByLabel('Number of days').fill('2')
    await page.getByLabel('Budget (TL)').fill('3000')
    await page.getByLabel('Mid-range').check()
    await page.getByLabel('Relaxed').check()
    await page.getByRole('button', { name: 'Plan my trip' }).click()

    await expect(page.getByText('The start date cannot be in the past')).toBeVisible()
    await expect(page.getByText('Choose at least one interest')).toBeVisible()
    await expect(page.getByLabel('Budget (TL)')).toHaveValue('3000')
    await expect(page.getByLabel('Start date')).toHaveAttribute('aria-invalid', 'true')
    await expectNoSeriousA11yViolations(page, 'trip form with field errors')
  })

  test('a budget with a thousands separator is refused before sending (FR-18)', async ({
    page,
    traveler,
  }) => {
    await logIn(page, traveler.email)
    let sent = false
    page.on('request', (r) => {
      if (r.url().endsWith('/api/v1/routes') && r.method() === 'POST') sent = true
    })

    await page.getByLabel('Budget (TL)').fill('15,000')
    await page.getByRole('button', { name: 'Plan my trip' }).click()

    await expect(
      page.getByText('Enter the budget without thousands separators, e.g. 15000 or 15000.50'),
    ).toBeVisible()
    await expect(page.getByLabel('Budget (TL)')).toBeFocused()
    expect(sent).toBe(false)
  })
})
