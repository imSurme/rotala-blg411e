/** Marking a visit as visited during the trip (FR-81, CR-21). Tests NFR-19 and NFR-20 too. */
import { STORED } from '../unit/frontend/storedRoute'
import { expect, expectNoSeriousA11yViolations, logIn, test } from './helpers'

test('a visit marked as visited has a tick in the list and on the map', async ({
  page,
  traveler,
}, info) => {
  let marked: number[] = []
  await page.route('**/api/v1/routes**', (r) => {
    const { pathname } = new URL(r.request().url())
    if (pathname.includes('/visited/')) {
      marked = r.request().method() === 'PUT' ? [Number(pathname.split('/').at(-1))] : []
      return r.fulfill({ json: { place_ids: marked } })
    }
    const route = { ...STORED, visited_place_ids: marked }
    return r.fulfill({
      json: pathname.endsWith('/routes')
        ? { saved: [{ ...route, ...route.trip }], drafts: [] }
        : route,
    })
  })
  await logIn(page, traveler.email)
  const open = async () => {
    await page.getByRole('button', { name: 'My routes', exact: true }).first().click()
    await page.getByRole('button', { name: 'Open', exact: true }).click()
  }
  await open()
  const button = page.getByRole('button', { name: 'Visited: Topkapı Palace' })
  const pin = page.locator('.map-pin.is-visited')
  await expect(button).toHaveAttribute('aria-pressed', 'false')
  await expect(pin).toHaveCount(0)

  await button.click()
  await expect(button).toHaveAttribute('aria-pressed', 'true')
  await expect(pin).toHaveText('2')
  expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(32)
  const wider = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(await wider()).toBeLessThanOrEqual(0)
  await expectNoSeriousA11yViolations(page, 'a visit marked as visited')
  await page.screenshot({ path: info.outputPath('visited.png'), fullPage: true })

  await open()
  await expect(button).toHaveAttribute('aria-pressed', 'true')
  await button.click()
  await expect(button).toHaveAttribute('aria-pressed', 'false')
  await expect(pin).toHaveCount(0)
})
