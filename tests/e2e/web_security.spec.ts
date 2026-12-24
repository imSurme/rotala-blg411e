/** NFR-12: text from OpenStreetMap, Wikidata and the LLM is shown as plain text in a real browser. */
import { STORED } from '../unit/frontend/storedRoute'
import { expect, logIn, test } from './helpers'

const SCRIPT = '<script>window.injected = 1</script>'
const IMAGE = '<img src="x" onerror="window.injected = 1">'

test('a place name and an explanation with a script are shown as plain text (NFR-12)', async ({
  page,
  traveler,
}) => {
  const name = `Tower ${SCRIPT}${IMAGE}`
  const route = structuredClone(STORED)
  route.title = `Trip ${IMAGE}`
  route.places['11'] = { ...route.places['11'], name, name_en: name }
  route.route.days[0].stops.find((s) => s.place_id === 11)!.explanation = `Because ${IMAGE}`
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: r.request().url().endsWith('/routes')
        ? { saved: [{ ...route, ...route.trip }], drafts: [] }
        : route,
    }),
  )
  await page.route('**/api/v1/routes/*/places/11', (r) =>
    r.fulfill({
      json: {
        place_id: 11,
        day_number: 1,
        position: 1,
        date: route.trip.start_date,
        arrival_minute: 546,
        departure_minute: 591,
        planned_cost_try: '0',
        website: 'javascript:window.injected=1',
        address: `Square ${IMAGE}`,
        hours: { status: 'unknown', source_url: null, visit_status: 'unknown', intervals: [] },
        current_fee: { amount_try: null, synthetic: false, assumed_free: false, source_url: null },
      },
    }),
  )
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await expect(page.getByText(route.title)).toBeVisible()
  await page.getByRole('button', { name: 'Open', exact: true }).click()

  await expect(page.locator('.stop').first()).toContainText(name)
  await expect(page.getByText(`Because ${IMAGE}`)).toBeVisible()
  await page.getByRole('button', { name: `Details for ${name}` }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText(`Square ${IMAGE}`)).toBeVisible()
  await expect(dialog.locator('a[href^="javascript:"]')).toHaveCount(0)

  await expect(page.locator('img[src="x"]')).toHaveCount(0)
  expect(await page.evaluate(() => 'injected' in window)).toBe(false)
})
