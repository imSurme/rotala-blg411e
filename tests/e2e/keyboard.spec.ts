/**
 * Keyboard-only walk-through of the first step (WBS-10.2, #103): what axe cannot check (NFR-20).
 * Every control is reached with Tab in reading order, shows a visible focus indicator, and the
 * login and the trip form are sent with the keyboard. Further manual checks: tests/e2e/README.md.
 */
import type { Locator, Page } from '@playwright/test'

import { PASSWORD, expect, headerPlanTrip, test, waitForLoginPage } from './helpers'

/** Without transitions, a style read right after a change is the style that is drawn. */
const NO_TRANSITIONS = '*, *::before, *::after { transition: none !important; }'

/**
 * Whether the focused element shows a focus indicator: it matches `:focus-visible`, and its look
 * (outline, ring, border), or for a hidden radio or checkbox the look of the card that wraps it,
 * differs from the look without the focus. Comparing with the same element matters: a selected tab, a checked
 * card and an invalid field already have a ring at rest.
 */
async function focusIsVisible(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null
    if (!el || el === document.body) return false
    const look = (node: Element | null) => {
      if (!node) return ''
      const s = getComputedStyle(node)
      return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor].join('|')
    }
    if (el instanceof HTMLInputElement && el.type === 'date') {
      // Inside a native date field, Tab also reaches the calendar button of its shadow DOM, whose
      // focus ring the browser draws itself and scripts cannot read (checked by hand, README.md).
      if (!el.matches(':focus')) return true
      // Blurring and focusing a date field again would move to its first part, so it is compared
      // with a text field of the same kind that has no focus.
      const resting = document.querySelector('input.input:not(:focus):not([aria-invalid="true"])')
      return el.matches(':focus-visible') && look(el) !== look(resting)
    }
    if (!el.matches(':focus-visible')) return false
    // A radio or checkbox is hidden inside its card, so only the card's look counts.
    const hidden = el instanceof HTMLInputElement && (el.type === 'radio' || el.type === 'checkbox')
    const shown = hidden ? [el.closest('label')] : [el, el.closest('label')]
    const focused = shown.map(look).join()
    el.blur()
    const resting = shown.map(look).join()
    el.focus({ focusVisible: true } as FocusOptions)
    return focused !== resting
  })
}

/** Presses Tab until `target` has the focus, checking a visible focus indicator at each stop. */
async function tabTo(page: Page, target: Locator, what: string, limit = 40): Promise<void> {
  for (let presses = 1; presses <= limit; presses++) {
    await page.keyboard.press('Tab')
    expect(await focusIsVisible(page), `visible focus on the way to ${what}`).toBe(true)
    if (await target.evaluate((el) => el === document.activeElement)) return
  }
  throw new Error(`${what} was not reached with Tab`)
}

test('the login and the trip form work with the keyboard alone (NFR-20)', async ({
  page,
  traveler,
}) => {
  await page.goto('/')
  await page.addStyleTag({ content: NO_TRANSITIONS })

  await tabTo(page, page.getByLabel('E-mail address'), 'the e-mail field')
  await page.keyboard.type(traveler.email)
  await tabTo(page, page.getByLabel('Password'), 'the password field')
  await page.keyboard.type(PASSWORD)
  await page.keyboard.press('Enter')

  // After #106 a login opens "My routes"; "Plan a trip" is in the header.
  if ((await waitForLoginPage(page)) === 'my routes') {
    await headerPlanTrip(page).focus()
    await page.keyboard.press('Enter')
  }
  await expect(page.getByLabel('Start date')).toBeVisible()

  // Each target is reached by tabbing forward from the previous one, which checks the reading
  // order: a control out of order would only be reached after wrapping around the page.
  await tabTo(page, page.getByLabel('Start date'), 'the start date')
  await tabTo(page, page.getByRole('button', { name: 'Fewer days' }), 'the fewer-days button')
  await tabTo(page, page.getByLabel('Number of days'), 'the number of days')
  await tabTo(page, page.getByRole('button', { name: 'More days' }), 'the more-days button')
  await tabTo(page, page.getByLabel('Budget (TL)'), 'the budget')
  await page.keyboard.type('3000')
  await tabTo(page, page.getByLabel('Economy'), 'the budget level')
  await page.keyboard.press('ArrowRight') // Mid-range: a radio group moves with the arrows
  await tabTo(page, page.getByLabel('Relaxed'), 'the pace')
  await page.keyboard.press('Space')
  await tabTo(page, page.getByLabel('Foreign visitor'), 'the visitor type (checked at the start)')
  await tabTo(page, page.getByLabel('Museums'), 'the interests')
  await page.keyboard.press('Space')
  await tabTo(page, page.getByRole('button', { name: 'Plan my trip' }), 'the button')

  await page.keyboard.press('Enter')

  // The start date and the days were left empty: the form names both and keeps the rest.
  await expect(page.getByLabel('Start date')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByLabel('Number of days')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByLabel('Mid-range')).toBeChecked()
  await expect(page.getByLabel('Museums')).toBeChecked()
  await expect(page.getByLabel('Budget (TL)')).toHaveValue('3000')
})
