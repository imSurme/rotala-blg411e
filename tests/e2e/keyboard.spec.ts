/**
 * Keyboard-only walk-through of the first step (WBS-10.2, #103): what axe cannot check (NFR-20).
 * Every control is reached with Tab in reading order, shows a visible focus indicator, and the
 * login and the trip form are sent with the keyboard. Further manual checks: tests/e2e/README.md.
 */
import { expect, test, type Locator, type Page } from '@playwright/test'

import { PASSWORD, newTraveler } from './helpers'

/** Whether the focused element shows a focus indicator. */
async function focusIsVisible(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null
    if (!el || el === document.body) return false
    // An outline or a ring (box-shadow) on the control, or on the card that wraps a hidden
    // radio or checkbox (`.choice:has(input:focus-visible)`, `.pill:has(...)`).
    const shows = (node: Element | null) => {
      if (!node) return false
      const style = getComputedStyle(node)
      const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0
      return outline || style.boxShadow !== 'none'
    }
    // Inside a native date field, Tab also reaches the calendar button of its shadow DOM, whose
    // focus ring the browser draws itself and scripts cannot read (checked by hand, README.md).
    const nativePart = el instanceof HTMLInputElement && el.type === 'date' && !el.matches(':focus')
    return nativePart || shows(el) || shows(el.closest('label'))
  })
}

/** Presses Tab until `target` has the focus, checking a visible focus indicator at each stop. */
async function tabTo(page: Page, target: Locator, what: string, limit = 40): Promise<void> {
  for (let presses = 1; presses <= limit; presses++) {
    await page.keyboard.press('Tab')
    await page.waitForTimeout(200) // the focus ring fades in over 150 ms
    expect(await focusIsVisible(page), `visible focus on the way to ${what}`).toBe(true)
    if (await target.evaluate((el) => el === document.activeElement)) return
  }
  throw new Error(`${what} was not reached with Tab`)
}

test('the login and the trip form work with the keyboard alone (NFR-20)', async ({
  page,
  request,
}) => {
  const email = await newTraveler(request)
  await page.goto('/')

  await tabTo(page, page.getByLabel('E-mail address'), 'the e-mail field')
  await page.keyboard.type(email)
  await tabTo(page, page.getByLabel('Password'), 'the password field')
  await page.keyboard.type(PASSWORD)
  await page.keyboard.press('Enter')

  // After #106 a login opens "My routes"; "Plan a trip" is in the header.
  const planTrip = page.getByRole('button', { name: 'Plan a trip' })
  if (await planTrip.isVisible().catch(() => false)) {
    await planTrip.focus()
    await page.keyboard.press('Enter')
  }
  await expect(page.getByLabel('Start date')).toBeVisible()

  // Each target is reached by tabbing forward from the previous one, which checks the reading
  // order: a control out of order would only be reached after wrapping around the page.
  await tabTo(page, page.getByLabel('Budget (TL)'), 'the budget')
  await page.keyboard.type('3000')
  await tabTo(page, page.getByLabel('Economy'), 'the budget level')
  await page.keyboard.press('ArrowRight') // Mid-range: a radio group moves with the arrows
  await tabTo(page, page.getByLabel('Relaxed'), 'the pace')
  await page.keyboard.press('Space')
  await tabTo(page, page.getByLabel('Museums'), 'the interests')
  await page.keyboard.press('Space')
  await tabTo(page, page.getByRole('button', { name: 'Plan my trip' }), 'the button')

  await page.keyboard.press('Enter')

  // The start date and the days were left empty: the form names them and keeps the rest.
  await expect(page.locator('[aria-invalid="true"]').first()).toBeVisible()
  await expect(page.getByLabel('Mid-range')).toBeChecked()
  await expect(page.getByLabel('Museums')).toBeChecked()
  await expect(page.getByLabel('Budget (TL)')).toHaveValue('3000')
})
