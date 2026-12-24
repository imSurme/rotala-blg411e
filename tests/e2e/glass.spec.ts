/** SC-01, SC-04. Motion must preserve focus, route identity and non-drag controls (NFR-19, NFR-20). */
import type { Page } from '@playwright/test'
import { expect, test, logIn, expectNoSeriousA11yViolations } from './helpers'
import { STORED } from '../unit/frontend/storedRoute'

test.skip(process.env.VITE_CONTROLS === 'plain', 'the build has native controls, without glass')

const hasWebgl2 = (page: Page) =>
  page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'))

/** The shader compiles in the background, and the page keeps the flat look until it is done. */
async function waitForGlass(page: Page) {
  if (!(await hasWebgl2(page))) return
  await expect(page.locator('[data-glass-ready]').first()).toBeVisible({ timeout: 15_000 })
}

test('the login page works with the flat look while the shader compiles, then gets its glass (NFR-21)', async ({
  page,
}) => {
  // A graphics card whose compiler is not done until the test says so.
  await page.addInitScript(() => {
    if (typeof WebGL2RenderingContext === 'undefined') return
    const COMPLETION_STATUS = 0x91b1
    const gl = WebGL2RenderingContext.prototype
    const { getProgramParameter, getSyncParameter } = gl
    const done = () => 'compiled' in window
    gl.getProgramParameter = function (program, name) {
      if (name === COMPLETION_STATUS && !done()) return false
      return getProgramParameter.call(this, program, name)
    }
    gl.getSyncParameter = function (sync, name) {
      return done() ? getSyncParameter.call(this, sync, name) : this.UNSIGNALED
    }
  })
  await page.goto('/')
  test.skip(!(await hasWebgl2(page)), 'without WebGL 2 the flat look is the only one')
  const tabs = page.locator('.tabs')
  const pill = tabs.locator('[data-glass-highlight]')
  const submit = page.locator('.auth-form [data-glass-host]')
  const choose = async (name: string) => {
    const tab = page.getByRole('tab', { name })
    await tab.click()
    await expect(tab).toHaveAttribute('aria-selected', 'true')
    await expect
      .poll(async () => (await pill.boundingBox())!.x - (await tab.boundingBox())!.x)
      .toBeCloseTo(0, 0)
  }
  await choose('Register')
  await page.getByLabel('E-mail address').fill('visitor@example.com')
  await expect(submit).toBeEnabled()
  await expect(submit).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await expect(page.locator('[data-glass-ready]')).toHaveCount(0)

  await page.evaluate(() => Object.assign(window, { compiled: true }))
  await expect(submit).toHaveAttribute('data-glass-ready', '', { timeout: 15_000 })
  await expect(page.getByLabel('E-mail address')).toHaveValue('visitor@example.com')
  // The lens was there before its engine: it travels from now on.
  await tabs.evaluate((track) =>
    new MutationObserver(() => track.setAttribute('data-observed', 'true')).observe(track, {
      attributeFilter: ['data-glass-traveling'],
    }),
  )
  await choose('Log in')
  await expect(tabs).toHaveAttribute('data-observed', 'true')
})

test('the lens follows rapid selection, reflows and respects reduced motion', async ({ page }) => {
  await page.goto('/')
  const lens = page.locator('.tabs [data-glass-highlight]')
  const login = page.getByRole('tab', { name: 'Log in' })
  const register = page.getByRole('tab', { name: 'Register' })
  await expect(lens).toBeVisible()
  await expect(page.locator('.tabs[data-glass-host] > canvas')).toHaveCSS('pointer-events', 'none')
  await expect(page.locator('.auth-form [data-glass-drop]')).toBeVisible()
  await expect(page.locator('.auth-form [data-glass-host]')).toHaveAttribute('data-state', 'idle')
  // Observe the real lens travelling, including on machines too slow for a timed screenshot.
  await page.locator('.tabs').evaluate((track) => {
    new MutationObserver((changes) => {
      if (changes.some((change) => change.attributeName === 'data-glass-traveling'))
        track.setAttribute('data-observed', 'true')
    }).observe(track, { attributes: true })
  })
  await waitForGlass(page)
  await register.click()
  if (await hasWebgl2(page)) {
    await expect(page.locator('.tabs')).toHaveAttribute('data-observed', 'true')
  }
  await login.click()
  await register.focus()
  await register.press('Home')
  await expect(login).toBeFocused()
  const aligned = async () =>
    Math.abs((await lens.boundingBox())!.x - (await login.boundingBox())!.x) < 1
  await expect.poll(aligned).toBe(true)
  const size = page.viewportSize()!
  await page.setViewportSize({ width: size.width === 360 ? 430 : 390, height: size.height })
  await expect.poll(aligned).toBe(true)
  await page.setViewportSize(size)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await register.click()
  expect(await lens.evaluate((el) => el.getAnimations().length)).toBe(0)
  expect(Math.abs((await lens.boundingBox())!.x - (await register.boundingBox())!.x)).toBeLessThan(
    1,
  )
  await expect(page.locator('.sample[data-glass-host] > canvas')).toHaveCount(1)
  await expect(page.locator('.tabs')).not.toHaveAttribute('data-glass-moving', '')
})

test('a saved cover travels into the route, a dialog returns focus and the sheet follows the pointer', async ({
  page,
  traveler,
}) => {
  const other = { ...STORED, id: 'second', title: 'Weekend' }
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: r.request().url().endsWith('/routes')
        ? { saved: [STORED, other].map((item) => ({ ...item, ...item.trip })), drafts: [] }
        : other,
    }),
  )
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  const card = page.getByRole('listitem', { name: 'Weekend' })
  const src = await card.locator('.cover').getAttribute('src')
  await card.getByRole('button', { name: 'Open' }).click()
  await expect(page.locator('.route-header .cover')).toHaveAttribute('src', src!)
  await expect(page.locator('.floating-stop[data-glass-host] > canvas')).toHaveCount(1)
  await expect(page.locator('.fit-map[data-glass-host] > canvas')).toHaveCount(1)
  const add = page.getByRole('button', { name: 'Add a place' })
  await add.click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(add).toBeFocused()
  if (page.viewportSize()!.width <= 960) {
    const handle = page.locator('.sheet-handle')
    await handle.scrollIntoViewIfNeeded()
    const { x, y, width } = (await handle.boundingBox())!
    await page.mouse.move(x + width / 2, y + 10)
    await page.mouse.down()
    await page.mouse.move(x + width / 2, y - 82, { steps: 6 })
    expect((await handle.boundingBox())!.y).toBeLessThan(y - 70)
    await page.mouse.move(x + width / 2, y - 210, { steps: 4 })
    await page.mouse.up()
    await expect(page.getByRole('button', { name: 'List', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await expect(page.locator('.route-map')).toBeHidden()
    await page.getByRole('button', { name: 'Both' }).click()
    await expect(page.locator('.route-map')).toBeVisible()
  }
  await page.getByRole('button', { name: 'Back to My routes' }).click()
  await expect(card.locator('.cover')).toHaveAttribute('src', src!)
})

test('the original action droplet waits on the request and splits on refusal (FR-20, FR-21)', async ({
  page,
  traveler,
}) => {
  await logIn(page, traveler.email)
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  let sent = 0
  await page.route('**/api/v1/routes', async (r) => {
    sent++
    await pending
    return r.fulfill({ status: 503, json: { detail: 'Try planning again.' } })
  })
  const button = page.getByRole('button', { name: 'Plan my trip' })
  await expect(page.locator('.summary[data-glass-host] > canvas')).toHaveCount(1)
  await expect(page.locator('.topnav[data-glass-host] > canvas')).toHaveCount(1)
  // The visitor type and the transport mode start chosen; the budget level does not.
  await expect(page.locator('.choices-compact [data-glass-highlight]')).toHaveCount(2)
  await button.click()
  await expect(button).toHaveAttribute('data-state', 'pending')
  await expect(button.locator('[data-glass-spin]')).toBeVisible()
  await expect(button).toBeDisabled()
  release()
  await expect(page.getByText('Try planning again.')).toBeVisible()
  await expect(button).toHaveAttribute('data-state', 'idle')
  await expect(button).toBeEnabled()
  expect(sent).toBe(1)
  await expectNoSeriousA11yViolations(page, 'plan button after refusal')
})

test('the plan button shows its full label on the first frame after returning (NFR-20)', async ({
  page,
  traveler,
}) => {
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await expect(page.getByRole('heading', { name: 'My routes' })).toBeVisible()
  const launcher = page.getByRole('navigation').getByRole('button', { name: 'Plan a trip' })
  // Read the first frame, before an automatic Playwright retry could hide clipping.
  const fits = await launcher.evaluate(async (control) => {
    if (!(control instanceof HTMLButtonElement)) return false
    control.click()
    await new Promise(requestAnimationFrame)
    const label = document.querySelector<HTMLElement>(
      '.planner:not([hidden]) .glass-submit .box-content',
    )!
    const letters = label.lastElementChild!.getBoundingClientRect()
    const mask = label.getBoundingClientRect()
    return letters.width > 0 && letters.left >= mask.left && letters.right <= mask.right
  })
  expect(fits).toBe(true)
})

test('a tab does not flash its resting pill before the lens travels to it', async ({
  page,
  traveler,
}) => {
  test.skip(!(await hasWebgl2(page)), 'without WebGL 2 there is no lens, only the resting pill')
  await logIn(page, traveler.email)
  await waitForGlass(page)
  const nav = page.getByRole('navigation', { name: 'Pages' })
  // Every frame from the click until the lens has drawn: the new tab's pill stays hidden and
  // the old one stays where it was, so nothing blinks (the team's bug list, item 3).
  const framesUntilTheLens = (name: string) =>
    nav.evaluate(async (track, name) => {
      const tab = [...track.querySelectorAll('button')].find((b) => b.textContent?.includes(name))!
      tab.click()
      const frames: { newPillShows: boolean; oldPillShows: boolean }[] = []
      for (let frame = 0; frame < 60; frame++) {
        await new Promise(requestAnimationFrame)
        if (track.hasAttribute('data-glass-moving')) break
        const pill = tab.querySelector<HTMLElement>('[data-glass-highlight]')
        const style = pill && getComputedStyle(pill)
        frames.push({
          newPillShows: !!style && style.visibility !== 'hidden' && style.opacity !== '0',
          oldPillShows: !!track.querySelector('[data-glass-held]'),
        })
      }
      return frames
    }, name)
  for (const name of ['My routes', 'Account', 'Plan a trip', 'My routes']) {
    await expect(nav).not.toHaveAttribute('data-glass-moving')
    for (const frame of await framesUntilTheLens(name))
      expect(frame, name).toEqual({ newPillShows: false, oldPillShows: true })
  }
})
