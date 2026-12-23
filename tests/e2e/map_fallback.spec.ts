/**
 * The default map and its fallback, with both map servers stubbed, so nothing here depends on
 * them. Tests FR-56, NFR-04 and NFR-29.
 */
import type { Page } from '@playwright/test'

import { STORED } from '../unit/frontend/storedRoute'
import { expect, logIn, test } from './helpers'

const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

/** Opens a stored route; returns the picture tiles the page asked OpenStreetMap for. */
async function openRoute(page: Page, email: string): Promise<string[]> {
  const pictures: string[] = []
  await page.route('**://tile.openstreetmap.org/**', (request) => {
    pictures.push(request.request().url())
    return request.fulfill({ contentType: 'image/png', body: PIXEL })
  })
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
  return pictures
}

/** OpenFreeMap says where its parts are, and answers every request for one with this status. */
const openFreeMap = (page: Page, status: number) =>
  page.route('**://tiles.openfreemap.org/**', (request) =>
    request.request().url().endsWith('/planet')
      ? request.fulfill({
          json: { tilejson: '3.0.0', tiles: ['https://tiles.openfreemap.org/t/{z}/{x}/{y}.pbf'] },
        })
      : request.fulfill({ status }),
  )

test('the default map is drawn without a picture tile from OpenStreetMap', async ({
  page,
  traveler,
}) => {
  await openFreeMap(page, 204)
  const pictures = await openRoute(page, traveler.email)
  await expect(page.locator('.route-map .maplibregl-canvas')).toHaveCount(1)
  // Long enough for a map that cannot start to give way to the picture tiles.
  await page.waitForTimeout(2000)
  await expect(page.locator('.route-map .maplibregl-canvas')).toHaveCount(1)
  expect(pictures).toEqual([])
})

test('OpenStreetMap tiles take over when OpenFreeMap has no parts (404)', async ({
  page,
  traveler,
}) => {
  await openFreeMap(page, 404)
  await openRoute(page, traveler.email)
  await expect(page.locator('.route-map .leaflet-tile-loaded').first()).toBeAttached()
  await expect(page.locator('.route-map .maplibregl-canvas')).toHaveCount(0)
})

test('OpenStreetMap tiles take over when OpenFreeMap cannot be reached', async ({
  page,
  traveler,
}) => {
  await page.route('**://tiles.openfreemap.org/**', (request) => request.abort())
  await openRoute(page, traveler.email)
  await expect(page.locator('.route-map .leaflet-tile-loaded').first()).toBeAttached()
  await expect(page.locator('.route-map .maplibregl-canvas')).toHaveCount(0)
  await expect(page.locator('.map-unavailable')).toHaveCount(0)
})
