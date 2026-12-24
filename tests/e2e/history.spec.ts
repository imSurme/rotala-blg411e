/** Back and Forward of the browser move between Rotala's pages (WBS-10.5, #274). Tests NFR-17. */
import { STORED } from '../unit/frontend/storedRoute'
import { expect, logIn, test } from './helpers'

test('Back and Forward keep the traveler in Rotala, with the typed trip', async ({
  page,
  traveler,
}) => {
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: r.request().url().endsWith('/routes')
        ? { saved: [{ ...STORED, ...STORED.trip }], drafts: [] }
        : STORED,
    }),
  )
  await logIn(page, traveler.email)
  await page.getByLabel('Budget (TL)').fill('15000')
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  const title = page.getByRole('heading', { level: 1, name: STORED.title! })
  await expect(title).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))

  await page.goBack()
  await expect(page.getByRole('heading', { level: 1, name: 'My routes' })).toBeVisible()
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await page.goBack()
  await expect(page.getByLabel('Budget (TL)')).toHaveValue('15000')
  await expect(page.getByLabel('Budget (TL)')).toBeVisible()
  await page.goForward()
  await page.goForward()
  await expect(title).toBeVisible()
  // Twice quickly: the second press comes before the first page is drawn.
  const entries = await page.evaluate(() => history.length)
  await page.evaluate(() => {
    history.back()
    history.back()
  })
  await expect(page.getByLabel('Budget (TL)')).toBeVisible()
  await page.evaluate(() => {
    history.forward()
    history.forward()
  })
  await expect(title).toBeVisible()
  expect(await page.evaluate(() => history.length)).toBe(entries)
  expect(new URL(page.url()).pathname).toBe('/')
})
