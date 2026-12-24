/**
 * The whole trip against the real API and database: plan, edit by hand, edit with sentences, save
 * and reopen (SC-01 to SC-04; FR-24, FR-27, FR-44 to FR-48, FR-51, FR-59, FR-60, FR-63). Nothing between
 * the page and the database is replaced; only the LLM's answers are scripted. It runs with
 * E2E_SCRIPTED_API=1 against `api_with_scripted_llm.py` (README.md).
 */
import type { Page } from '@playwright/test'

import { expect, expectNoSeriousA11yViolations, istanbulDate, logIn, test } from './helpers'

test.skip(!process.env.E2E_SCRIPTED_API, 'needs tests/e2e/api_with_scripted_llm.py')

const stops = (page: Page) =>
  page
    .locator('.stop[data-visit]')
    .evaluateAll((all) => all.map((e) => e.getAttribute('data-visit')))

async function ask(page: Page, sentence: string) {
  const field = page.getByRole('textbox', { name: 'Describe a change' })
  await field.fill(sentence)
  await page.getByRole('button', { name: 'Apply change' }).click()
}

test('plans, edits, saves and reopens a trip with the real API', async ({
  page,
  request,
  traveler,
}) => {
  test.slow() // the longest flow: about 30 s, the default limit, on a slower computer
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const headers = { Authorization: `Bearer ${traveler.token}` }

  // Generation: the 201's draft opens in the route view (UC-03).
  await logIn(page, traveler.email)
  await page.getByLabel('Start date').fill(istanbulDate(7))
  await page.getByLabel('Number of days').fill('2')
  await page.getByLabel('Budget (TL)').fill('25000')
  await page.getByLabel('Mid-range').check()
  await page.getByLabel('Relaxed').check()
  await page.getByLabel('Museums').check()
  await page.getByLabel('Palaces').check()
  const created = page.waitForResponse(
    (r) => r.url().endsWith('/api/v1/routes') && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: 'Plan my trip' }).click()
  const response = await created
  expect(response.status(), await response.text()).toBe(201)
  const { id } = (await response.json()) as { id: string }
  const stored = async () => (await request.get(`/api/v1/routes/${id}`, { headers })).json()
  await expect(page.getByRole('heading', { name: 'Draft' })).toBeVisible()
  const planned = await stops(page)
  expect(planned.length).toBeGreaterThan(1)

  // A manual edit: the first two visits change places.
  await page
    .locator('.stop[data-visit]')
    .first()
    .getByRole('button', { name: /^Move .* down$/ })
    .click()
  await expect.poll(() => stops(page)).toEqual([planned[1], planned[0], ...planned.slice(2)])
  expect((await stored()).version).toBe(2)

  // A question, with the answers to pick; nothing changes until it is answered.
  const panel = page.locator('.ai-panel')
  await ask(page, 'Change my budget')
  await expect(panel.getByText('What should the new budget be?')).toBeVisible()
  expect((await stored()).version).toBe(2)
  await expectNoSeriousA11yViolations(page, 'a clarification question')
  await panel.getByRole('button', { name: '30000 TL' }).click()
  await expect(panel.getByText('Budget set to ₺30,000.')).toBeVisible()
  expect(await stored()).toMatchObject({ version: 3, trip: { budget_try: '30000.00' } })
  expect(await stops(page)).toEqual([planned[1], planned[0], ...planned.slice(2)])

  // A sentence that changes nothing says so; an unknown place offers the search.
  await ask(page, 'Walk at most 40 minutes')
  await expect(panel.getByText(/A limit of 40 minutes was not used/)).toBeVisible()
  await ask(page, 'Book me a hotel')
  await expect(panel.getByText('This kind of change is not supported yet.')).toBeVisible()
  await expect(panel.getByText(/You can change: the budget/)).toBeVisible()
  await ask(page, 'Add Atlantis Museum of Nowhere')
  await panel.getByRole('button', { name: 'Search for a place' }).click()
  await expect(page.getByLabel('Place name or area')).toHaveValue('Atlantis Museum of Nowhere')
  await page.keyboard.press('Escape')
  expect((await stored()).version).toBe(3)

  // The route changes elsewhere: this page's version is stale (FR-63).
  const elsewhere = await request.delete(`/api/v1/routes/${id}/visits/${planned[0]}?version=3`, {
    headers,
  })
  expect(elsewhere.status(), await elsewhere.text()).toBe(200)
  await ask(page, 'Walk at most 10 minutes')
  await expect(panel.getByRole('alert')).toBeVisible()
  expect(await stops(page)).toContain(planned[0])
  await panel.getByRole('button', { name: 'Reload' }).click()
  await expect.poll(() => stops(page)).not.toContain(planned[0])
  await ask(page, 'Walk at most 10 minutes')
  await expect(panel.getByText('Walks of at most 10 minutes.')).toBeVisible()
  const edited = await stops(page)

  // The last edit is taken back in one step, with the keyboard (CR-16, FR-48), then asked again.
  const undo = panel.getByRole('button', { name: 'Undo last edit' })
  await expectNoSeriousA11yViolations(page, 'an applied edit with its undo button')
  expect((await stored()).preferences.max_walking_minutes).toBe(10)
  await undo.focus()
  await page.keyboard.press('Enter')
  await expect(panel.getByText('The last edit was undone.')).toBeFocused()
  await expect(undo).toHaveCount(0)
  expect(await stored()).toMatchObject({
    version: 6,
    preferences: { max_walking_minutes: null },
    trip: { budget_try: '30000.00' },
  })
  await ask(page, 'Walk at most 10 minutes')
  await expect(panel.getByText('Walks of at most 10 minutes.')).toBeVisible()
  expect(await stops(page)).toEqual(edited)

  // Saved and reopened as it was left.
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByLabel('Title', { exact: true }).fill('Real weekend')
  await page.getByRole('button', { name: 'Save route' }).click()
  await expect(page.getByRole('heading', { name: 'Real weekend' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'My routes' }).click()
  await page
    .getByRole('listitem', { name: 'Real weekend' })
    .getByRole('button', { name: 'Open' })
    .click()
  await expect(page.getByRole('heading', { name: 'Real weekend' })).toBeVisible()
  expect(await stops(page)).toEqual(edited)
  expect(await stored()).toMatchObject({
    version: 8,
    status: 'saved',
    trip: { budget_try: '30000.00' },
  })

  // In Turkish the reasons are translated once and stored; the route stays as it is (CR-26).
  const reasons = page.locator('.stop-why')
  const asked: string[] = []
  page.on('request', (r) => r.url().endsWith('/explanations') && asked.push(r.url()))
  await expect(reasons.first()).toHaveText('Chosen for your interests.')
  await page.getByRole('button', { name: 'TR, Türkçe' }).click()
  await expect(reasons.first()).toHaveText('İlgi alanlarına göre seçildi.')
  await page.getByRole('button', { name: 'EN, English' }).click()
  await expect(reasons.first()).toHaveText('Chosen for your interests.')
  await page.getByRole('button', { name: 'TR, Türkçe' }).click()
  await expect(reasons.first()).toHaveText('İlgi alanlarına göre seçildi.')
  expect(asked).toHaveLength(1)
  expect(await stored()).toMatchObject({ version: 8, explanation_languages: ['en'] })
  expect(errors).toEqual([])
})
