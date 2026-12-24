/** Zooming the day's map with the mouse wheel, without the map server. Tests FR-56. */
import type { Page } from '@playwright/test'

import { STORED } from '../unit/frontend/storedRoute'
import { expect, logIn, test } from './helpers'

/** Opens a saved route; the result is its map and the scale on it, which tells the zoom. */
async function openMap(page: Page, email: string) {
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
  await logIn(page, email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  const map = page.locator('.route-map')
  const scale = map.locator('.leaflet-control-scale-line')
  await expect(scale).toHaveText(/m$/)
  const box = (await map.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + 60)
  return { map, scale }
}

test('the mouse wheel zooms the map and does not scroll the page', async ({ page, traveler }) => {
  const { scale } = await openMap(page, traveler.email)
  const before = await scale.textContent()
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

test('the map ends at a building and at the region, and stays there when the window changes', async ({
  page,
  traveler,
}) => {
  const { scale } = await openMap(page, traveler.email)
  /** Turns the wheel until the scale says this, then twice more: it must end there. */
  const turnTo = async (end: string, way: 1 | -1) => {
    const turn = async () => {
      await page.mouse.wheel(0, way * 400)
      await page.waitForTimeout(350)
    }
    await expect(async () => {
      await turn()
      expect(await scale.textContent()).toBe(end)
    }).toPass({ timeout: 12_000 })
    await turn()
    await turn()
    await expect(scale).toHaveText(end)
  }

  await turnTo('20 m', -1)
  // E.g. a turned phone or its address bar: the traveler's own view is not taken away.
  const size = page.viewportSize()!
  await page.setViewportSize({ width: size.width, height: size.height - 90 })
  await page.waitForTimeout(400)
  await expect(scale).toHaveText('20 m')

  await turnTo('30 km', 1)
})
