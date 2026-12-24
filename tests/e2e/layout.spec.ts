/**
 * The layout of long texts and messages, which only a real browser can measure (WBS-10.5, #274).
 * Tests NFR-17, NFR-19 and NFR-20.
 */
import type { Page } from '@playwright/test'

import { STORED } from '../unit/frontend/storedRoute'
import { expect, expectNoSeriousA11yViolations, logIn, test } from './helpers'

test('a long name of the accommodation does not make the page wider (NFR-19)', async ({
  page,
  traveler,
}) => {
  const stay = {
    ...STORED.trip.accommodation!,
    name: 'A boutique hotel and guest house with a very long name close to Taksim Square, Beyoğlu',
  }
  const route = { ...STORED, trip: { ...STORED.trip, accommodation: stay } }
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: r.request().url().endsWith('/routes')
        ? { saved: [{ ...route, ...route.trip }], drafts: [] }
        : route,
    }),
  )
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  const strip = page.getByRole('list', { name: 'Active trip preferences' })
  await expect(strip).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'route with a long accommodation name')
  if (page.viewportSize()!.width > 960) {
    await expect(strip).not.toHaveAttribute('tabindex')
    return
  }

  // On a phone the preferences are one row with the whole name; the keyboard reaches its end.
  expect((await strip.boundingBox())!.height).toBeLessThan(40)
  const name = strip.getByText(stay.name)
  expect(await name.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  await page.getByRole('button', { name: 'Back to My routes' }).focus()
  await page.keyboard.press('Tab')
  await expect(strip).toBeFocused()
  const scrolled = () => strip.evaluate((el) => el.scrollLeft)
  const before = await scrolled()
  await page.keyboard.press('ArrowRight')
  await expect.poll(scrolled).toBeGreaterThan(before)
  await strip.evaluate((el) => el.scrollTo({ left: el.scrollWidth, behavior: 'instant' }))
  await expect(strip).not.toHaveAttribute('data-more')
})

test('the message of the budget is under its field, which stays with its label (NFR-17)', async ({
  page,
  traveler,
}) => {
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'Plan my trip' }).click()
  const message = page.getByText('Enter your total budget')
  await expect(message).toBeVisible()

  const box = async (locator: ReturnType<Page['locator']>) => (await locator.boundingBox())!
  const label = await box(page.locator('label[for="budget_try"]'))
  const field = await box(page.getByLabel('Budget (TL)'))
  const error = await box(message)
  expect(field.y - (label.y + label.height)).toBeLessThan(16)
  expect(error.y - (field.y + field.height)).toBeGreaterThanOrEqual(0)
  expect(error.y - (field.y + field.height)).toBeLessThan(16)
  await expectNoSeriousA11yViolations(page, 'trip form with every message')
})

test('the languages in the header are easy to hit (NFR-20)', async ({ page, traveler }) => {
  await logIn(page, traveler.email)
  for (const name of ['EN, English', 'TR, Türkçe']) {
    const target = (await page.getByRole('button', { name }).boundingBox())!
    expect(Math.min(target.width, target.height)).toBeGreaterThanOrEqual(32)
  }
})

test('the names of the pages stay in the header when a finger or the wheel moves over them (NFR-17)', async ({
  page,
  traveler,
}) => {
  await logIn(page, traveler.email)
  const pages = page.getByRole('navigation', { name: 'Pages' })
  // The glass over the names is taller than the header.
  await expect(pages.locator('canvas')).toBeAttached()
  const name = pages.getByRole('button', { name: 'My routes' })
  const before = (await name.boundingBox())!
  await name.hover()
  await page.mouse.wheel(0, 200)
  await page.waitForTimeout(300)
  expect((await name.boundingBox())!.y).toBe(before.y)
})

test('the login picture grows with larger text and cuts none of it (NFR-19)', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  // Text-only zoom of 200%, as a browser's setting for larger text does it.
  await page.evaluate(() => {
    const texts = [...document.querySelectorAll<HTMLElement>('.destination-content *')]
    const sizes = texts.map((el) => parseFloat(getComputedStyle(el).fontSize))
    texts.forEach((el, i) => (el.style.fontSize = `${sizes[i] * 2}px`))
  })
  const picture = page.locator('.entry .destination')
  const uncut = async () => {
    const [box, content] = [picture, page.locator('.destination-content')].map((l) => l.boundingBox())
    expect((await content)!.y).toBeGreaterThanOrEqual((await box)!.y - 1)
    expect(await picture.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
  }
  await uncut()
  // The longest word in the narrowest picture beside the form.
  await page.getByRole('button', { name: 'TR, Türkçe' }).click()
  await expect(page.getByRole('heading', { name: 'Tekrar hoş geldin' })).toBeVisible()
  await uncut()
  await page.setViewportSize({ width: 921, height: 768 })
  await uncut()
})
