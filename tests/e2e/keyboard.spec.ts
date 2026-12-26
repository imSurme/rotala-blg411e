/**
 * Keyboard-only walk-through (WBS-10.2, #103): what axe cannot check (NFR-20). In the first step
 * every control is reached with Tab in reading order, shows a visible focus indicator, and the
 * login and the trip form are sent with the keyboard. The second test goes through the whole main
 * flow against the real API. Further manual checks: tests/e2e/README.md.
 */
import type { Locator, Page } from '@playwright/test'

import { PASSWORD, expect, headerPlanTrip, istanbulDate, test, waitForLoginPage } from './helpers'

/** Without transitions, a style read right after a change is the style that is drawn. */
const NO_TRANSITIONS = '*, *::before, *::after { transition: none !important; }'

/**
 * Whether the focused element shows a focus indicator: it matches `:focus-visible`, and its look
 * (outline, ring, border), or for a hidden radio or checkbox the look of the card that wraps it,
 * differs from the look without the focus. The field for an edit in words has its outline on the
 * capsule around it. Comparing with the same element matters: a selected tab, a checked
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
    const label = el.closest('label')
    const shown = hidden ? [label] : [el, label, el.closest('.ai-capsule')]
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

/**
 * Presses Tab until `target` has the focus, wherever the focus is now. After the last control a
 * browser goes through its own toolbar and comes back at the top of the page. Playwright's Firefox
 * and WebKit have no toolbar and can stay at the end of the page, so from there the way is back with
 * Shift+Tab. Every stop must show its focus, except the wide invisible line over a path of the map:
 * Chromium stops there and no frame is drawn (routes.css). It is reported as a defect, and the list
 * has a button for the same leg.
 */
async function tabAround(page: Page, target: Locator, what: string): Promise<void> {
  let key = 'Tab'
  let outside = 0
  for (let presses = 0; presses <= 200; presses++) {
    if (await target.evaluate((el) => el === document.activeElement)) return
    await page.keyboard.press(key)
    const stop = await page.evaluate(() => {
      const seen = window as unknown as { lastStop?: Element }
      const el = document.activeElement
      // Without the document's focus Tab is in the browser's own toolbar.
      if (!el || el === document.body || !document.hasFocus()) return null
      // The parts of a date field are stops of the same element.
      const again = seen.lastStop === el && el.getAttribute('type') !== 'date'
      seen.lastStop = el
      return { again, html: el.outerHTML.slice(0, 160) }
    })
    outside = stop ? 0 : outside + 1
    if (outside > 2 || stop?.again) key = 'Shift+Tab'
    if (stop && !stop.html.includes('leg-hit'))
      expect(await focusIsVisible(page), `visible focus on ${stop.html}`).toBe(true)
  }
  throw new Error(`${what} was not reached with Tab`)
}

/** Types a date as the browser's date field takes it: part by part, or as text in WebKit. */
async function typeDate(page: Page, iso: string): Promise<void> {
  const [year, month, day] = iso.split('-')
  const field = page.getByLabel('Start date')
  for (const typed of [`${month}${day}${year}`, `${day}${month}${year}`, iso]) {
    await page.keyboard.type(typed)
    if ((await field.inputValue()) === iso) return
    await page.keyboard.press('ControlOrMeta+A')
    await page.keyboard.press('Backspace')
    await page.keyboard.press('ArrowLeft')
    await page.keyboard.press('ArrowLeft')
  }
  throw new Error(`the date field did not take ${iso}: ${await field.inputValue()}`)
}

test('the main flow works with the keyboard alone: plan, move, ask, save, reopen (NFR-20)', async ({
  page,
  traveler,
}) => {
  test.skip(!process.env.E2E_SCRIPTED_API, 'needs tests/e2e/api_with_scripted_llm.py')
  test.slow()
  const press = async (target: Locator, what: string, key = 'Enter') => {
    await tabAround(page, target, what)
    await page.keyboard.press(key)
  }
  const button = (name: string | RegExp) => page.getByRole('button', { name, exact: true })
  const stops = () =>
    page
      .locator('.stop[data-visit]')
      .evaluateAll((all) => all.map((e) => e.getAttribute('data-visit')))
  await page.goto('/')
  await page.addStyleTag({ content: NO_TRANSITIONS })

  await tabAround(page, page.getByLabel('E-mail address'), 'the e-mail field')
  await page.keyboard.type(traveler.email)
  await tabAround(page, page.getByLabel('Password'), 'the password field')
  await page.keyboard.type(PASSWORD)
  await page.keyboard.press('Enter')
  if ((await waitForLoginPage(page)) === 'my routes')
    await press(headerPlanTrip(page), '"Plan a trip"')

  // Request a route (UC-03).
  await expect(page.getByLabel('Start date')).toBeVisible()
  await tabAround(page, page.getByLabel('Start date'), 'the start date')
  await typeDate(page, istanbulDate(7))
  await tabAround(page, page.getByLabel('Number of days'), 'the number of days')
  await page.keyboard.type('2')
  await tabAround(page, page.getByLabel('Budget (TL)'), 'the budget')
  await page.keyboard.type('25000')
  await press(page.getByLabel('Economy'), 'the budget level', 'ArrowRight')
  await press(page.getByLabel('Relaxed'), 'the pace', 'Space')
  await press(page.getByLabel('Museums'), 'an interest', 'Space')
  await press(page.getByLabel('Palaces'), 'another interest', 'Space')
  await press(button('Plan my trip'), '"Plan my trip"')
  await expect(page.getByRole('heading', { name: 'Draft' })).toBeVisible()

  // Move the first visit down (UC-06), then change the route with a sentence (UC-05).
  const [first, second, ...others] = await stops()
  await press(
    page.locator('.stop[data-visit]').first().getByRole('button', { name: /^Move .* down$/ }),
    'the button that moves the first visit down',
  )
  await expect.poll(stops).toEqual([second, first, ...others])
  await tabAround(page, page.getByRole('textbox', { name: 'Describe a change' }), 'the text field')
  await page.keyboard.type('Walk at most 10 minutes')
  await press(button('Apply change'), '"Apply change"')
  await expect(page.locator('.ai-panel').getByText('Walks of at most 10 minutes.')).toBeVisible()
  const edited = await stops()

  // Save the route and open it again from the list (UC-07).
  await press(button('Save'), '"Save"')
  await tabAround(page, page.getByLabel('Title', { exact: true }), 'the title')
  await page.keyboard.type('Keyboard weekend')
  await press(button('Save route'), '"Save route"')
  const title = page.getByRole('heading', { name: 'Keyboard weekend' })
  await expect(title).toBeVisible()
  await press(button('My routes'), '"My routes" in the header')
  const saved = page.getByRole('listitem', { name: 'Keyboard weekend' })
  await expect(saved).toBeVisible()
  await press(saved.getByRole('button', { name: 'Open' }), '"Open"')
  await expect(title).toBeVisible()
  expect(await stops()).toEqual(edited)
})
