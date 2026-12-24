/** Zooming the day's map with the mouse wheel, without the map server. Tests FR-56. */
import { STORED } from '../unit/frontend/storedRoute'
import { expect, logIn, test } from './helpers'

test('the mouse wheel zooms the map and does not scroll the page', async ({ page, traveler }) => {
  // Parts without content: the map is there, and no notice lies over it.
  await page.route('**://tiles.openfreemap.org/**', (request) =>
    request.request().url().endsWith('/planet')
      ? request.fulfill({
          json: { tilejson: '3.0.0', tiles: ['https://tiles.openfreemap.org/t/{z}/{x}/{y}.pbf'] },
        })
      : request.fulfill({ status: 204 }),
  )
  await page.route('**/api/v1/routes**', (request) =>
    request.fulfill({
      json: request.request().url().endsWith('/routes')
        ? { saved: [{ ...STORED, ...STORED.trip }], drafts: [] }
        : STORED,
    }),
  )
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  const map = page.locator('.route-map')
  const scale = map.locator('.leaflet-control-scale-line')
  await expect(scale).toHaveText(/m$/)
  const before = await scale.textContent()
  const box = (await map.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + 60)
  const scrollable = () => document.documentElement.scrollHeight - window.innerHeight - scrollY
  const scrolled = await page.evaluate(() => window.scrollY)
  // The page could scroll the way the wheel turns.
  expect(await page.evaluate(scrollable)).toBeGreaterThan(0)

  for (let i = 0; i < 4; i += 1) {
    await page.mouse.wheel(0, 120)
    await page.waitForTimeout(100)
  }

  await expect(scale).not.toHaveText(before!)
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled)
})
