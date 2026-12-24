/** SC-01, SC-03, SC-04. Real account, deterministic generated draft and edit responses. */
import { expect, test, istanbulDate, logIn, expectNoSeriousA11yViolations } from './helpers'
import { CHEAPER, routeWith } from '../unit/frontend/cardRoutes'
import { STORED } from '../unit/frontend/storedRoute'

test('removing a visit fades the old row and draws the new path only with motion enabled (FR-48, FR-50, FR-56, NFR-20)', async ({
  page,
  traveler,
}) => {
  const route = structuredClone(STORED)
  await page.route('**/api/v1/routes**', (r) => {
    const request = r.request()
    if (request.url().endsWith('/routes'))
      return r.fulfill({ json: { saved: [{ ...route, ...route.trip }], drafts: [] } })
    if (request.method() === 'DELETE') {
      const id = Number(new URL(request.url()).pathname.split('/').at(-1))
      route.version++
      route.route.days[0].stops = route.route.days[0].stops.filter((s) => s.place_id !== id)
    }
    return r.fulfill({ json: route })
  })
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.locator('.map-pin')).toHaveCount(4)
  const watch = () => page.evaluate(() => {
    const observed = new Set<string>()
    const observer = new MutationObserver(() => {
      const ghost = document.querySelector('.stop-exit[inert][aria-hidden="true"]')
      if (ghost?.getAnimations().length) observed.add('fade')
      for (const animation of document.getAnimations()) {
        if (animation.id === 'route-trace') observed.add('trace')
        if (animation.id === 'stop-slide') observed.add('slide')
      }
    })
    observer.observe(document.body, { subtree: true, childList: true })
    return new Promise<string[]>((resolve) => {
      window.addEventListener('finish-check', () => {
        observer.disconnect()
        resolve([...observed].sort())
      }, { once: true })
    })
  })
  for (const reduced of [false, true]) {
    await page.emulateMedia({ reducedMotion: reduced ? 'reduce' : 'no-preference' })
    if (reduced) {
      await expect.poll(() => page.evaluate(() =>
        document.getAnimations().some((a) => a.id === 'route-trace' || a.id === 'stop-slide'),
      )).toBe(false)
    }
    const name = reduced ? 'Sultan Ahmed Mosque' : 'Topkapı Palace'
    const observed = watch()
    await page.getByRole('button', { name: 'Remove ' + name }).click()
    await expect(page.getByRole('listitem', { name })).toHaveCount(0)
    await expect(page.locator('.map-pin')).toHaveCount(reduced ? 2 : 3)
    await expect(page.locator('.stop-exit')).toHaveCount(0)
    await page.evaluate(() => window.dispatchEvent(new Event('finish-check')))
    expect(await observed).toEqual(reduced ? [] : ['fade', 'slide', 'trace'])
  }
})

test('plan, move a visit, save and reopen on any screen', async ({ page, traveler }) => {
  let route = {
    ...STORED,
    status: 'draft' as 'draft' | 'saved',
    title: null as string | null,
    trip: { ...STORED.trip, start_date: istanbulDate(7) },
  }
  await page.route('**/api/v1/routes**', async (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname
    if (path.endsWith('/routes') && req.method() === 'GET') {
      return r.fulfill({
        json: { saved: route.title ? [{ ...route, ...route.trip }] : [], drafts: [] },
      })
    }
    if (path.endsWith('/routes') && req.method() === 'POST') {
      expect(req.postDataJSON().accommodation).toMatchObject({
        name: 'Hotel',
        lat: expect.any(Number),
        lon: expect.any(Number),
      })
      return r.fulfill({ status: 201, json: route })
    }
    if (path.endsWith('/places/11'))
      return r.fulfill({
        json: {
          place_id: 11,
          day_number: 1,
          position: 1,
          date: route.trip.start_date,
          arrival_minute: 546,
          departure_minute: 591,
          planned_cost_try: '0',
          website: null,
          address: 'Example square',
          hours: {
            status: 'verified',
            source_url: null,
            visit_status: 'open',
            intervals: [{ opens_minute: 540, closes_minute: 1080, last_entry_minute: 1020 }],
          },
          current_fee: {
            amount_try: '150',
            synthetic: true,
            assumed_free: false,
            source_url: null,
          },
        },
      })
    if (path.endsWith('/move')) {
      expect(req.postDataJSON()).toEqual({ version: 4, direction: 'down' })
      const [first, second, ...rest] = route.route.days[0].stops
      route = {
        ...route,
        version: 5,
        route: {
          ...route.route,
          days: [
            {
              day_number: 1,
              stops: [{ ...second, position: 1 }, { ...first, position: 2 }, ...rest],
            },
            route.route.days[1],
          ],
        },
      }
    }
    if (req.method() === 'PATCH') {
      expect(req.postDataJSON()).toEqual({ version: 5, title: 'Weekend' })
      route = { ...route, version: 6, status: 'saved', title: 'Weekend' }
    }
    return r.fulfill({ json: route })
  })
  await logIn(page, traveler.email)
  await page.getByLabel('Start date').fill(istanbulDate(7))
  await page.getByLabel('Number of days').fill('2')
  await page.getByLabel('Budget (TL)').fill('15000')
  await page.getByLabel('Mid-range').check()
  await page.getByLabel('Relaxed').check()
  await page.getByLabel('Museums').check()
  await page.getByRole('button', { name: 'Choose on map' }).click()
  const stay = page.getByRole('region', { name: 'Accommodation map' })
  await expect(stay).toBeInViewport({ ratio: 0.99 })
  await expect(page.getByRole('button', { name: 'Use map center' })).toBeInViewport({ ratio: 0.99 })
  await stay.press('ArrowLeft')
  await page.getByRole('button', { name: 'Use map center' }).click()
  await page.getByLabel('Accommodation name').fill('Hotel')
  await page.getByRole('button', { name: 'Plan my trip' }).click()
  await expect(page.getByRole('heading', { name: 'Draft' })).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'route view')
  await page.getByRole('button', { name: 'Details for Sultan Ahmed Mosque' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('Example square')).toBeVisible()
  await expect(dialog.getByText(/Current fee · ₺150/)).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'visit details')
  await dialog.getByRole('button', { name: 'Close' }).click()
  const pane = await page.locator('.route-map .leaflet-map-pane').elementHandle()
  await page.getByRole('button', { name: 'Move Sultan Ahmed Mosque down' }).click()
  await expect(page.locator('.stop').first()).toHaveAccessibleName('Topkapı Palace')
  await expect(page.getByText('Stop 1 → 2')).toBeVisible()
  expect(await pane?.evaluate((el) => el.isConnected)).toBe(true)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByLabel('Title', { exact: true }).fill('Weekend')
  await page.getByRole('button', { name: 'Save route' }).click()
  await expect(page.getByRole('heading', { name: 'Weekend' })).toBeVisible()
  await page.getByRole('button', { name: 'Back to My routes' }).click()
  await expect(page.getByRole('button', { name: 'Open', exact: true })).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'saved routes')
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.locator('.stop').first()).toHaveAccessibleName('Topkapı Palace')
})

test('seven dates, keyboard markers, mobile list and place search (FR-52, FR-56–57)', async ({
  page,
  traveler,
}) => {
  const days = Array.from({ length: 7 }, (_, i) => ({
    ...STORED.route.days[i ? 1 : 0],
    day_number: i + 1,
  }))
  const trip = { ...STORED.trip, day_count: 7 }
  const route = {
    ...STORED,
    trip,
    route: { ...STORED.route, days },
    day_totals: days.map((d) => ({ ...STORED.day_totals[0], day_number: d.day_number })),
  }
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: r.request().url().endsWith('/routes')
        ? { saved: [{ ...STORED, ...trip }], drafts: [] }
        : route,
    }),
  )
  await page.route('**/api/v1/places/search**', (r) =>
    r.fulfill({
      json: {
        places: [
          {
            id: 19,
            name: 'Süleymaniye Camii',
            district: 'Fatih',
            category_code: 'place_of_worship',
          },
        ],
      },
    }),
  )
  await logIn(page, traveler.email)
  await page.getByRole('button', { name: 'My routes' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.getByRole('tab')).toHaveCount(7)
  const chat = page.getByRole('form', { name: 'Rotala AI' })
  await expect(chat).toBeInViewport({ ratio: 1 })
  const initialTop = (await chat.boundingBox())!.y
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  expect((await chat.boundingBox())!.y).toBeCloseTo(initialTop, 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await chat.getByRole('textbox').click()
  await expect(chat.getByText(/^Walk at most \d+ minutes$/)).toBeVisible()
  const edges = page.locator('.ai-edges')
  await expect(edges).toHaveCSS('pointer-events', 'none')
  await expect(chat.getByRole('group', { name: 'Quick edits' })).toBeInViewport({ ratio: 1 })
  expect(await chat.locator('.ai-panel').evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  await expect(chat.locator('.ai-rim')).toHaveCSS('background-image', /radial-gradient/)
  // A focus inside must not scroll the frame: that left an empty strip under the field.
  expect(await chat.locator('.ai-rim').evaluate((el) => {
    el.scrollTop = 200
    return el.scrollTop
  })).toBe(0)
  await expectNoSeriousA11yViolations(page, 'AI quick edits')
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await expect.poll(() => edges.evaluate((node) => node.getAnimations({ subtree: true }).length)).toBe(0)
  await page.keyboard.press('Escape')
  await expect(edges).toHaveCount(0)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await expect(chat.getByText(/^Walk at most \d+ minutes$/)).toBeHidden()
  await expect(page.getByRole('tab').last()).toBeInViewport()
  await expect(page.locator('.map-pin')).toHaveText(['H', '1', '2', '3'])
  const marker = page.getByRole('button', { name: 'Select Topkapı Palace' })
  await marker.press('Enter')
  await expect(page.getByRole('button', { name: 'Topkapı Palace', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expect(page.locator('.floating-stop')).toContainText('Topkapı Palace')
  await page.getByRole('tab').first().press('End')
  await expect(page.locator('.map-pin')).toHaveText(['H', '1'])
  if ((page.viewportSize()?.width ?? 0) < 960) {
    await page.getByRole('button', { name: 'Map', exact: true }).click()
    await expect(chat).toBeInViewport({ ratio: 1 })
    await page.getByRole('button', { name: 'List', exact: true }).click()
    await expect(chat).toBeInViewport({ ratio: 1 })
    await expect(page.locator('.route-map')).toBeHidden()
    await expect(page.getByRole('link', { name: /OpenStreetMap/ })).toBeVisible()
  }
  await expect(page.getByRole('button', { name: 'Remove Galata Tower' })).toBeDisabled()
  await page.getByRole('button', { name: 'Add a place' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Place name or area').fill('suleymaniye')
  await dialog.getByRole('button', { name: 'Search' }).click()
  await expect(dialog.getByRole('button', { name: 'Add Süleymaniye Camii' })).toBeVisible()
  await expect(dialog.getByRole('link', { name: /OpenStreetMap/ })).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'search for a visit')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Add a place' })).toBeFocused()
})

test('the museum card is shown with its price, saving and charge, in both languages (FR-70, NFR-19, NFR-20)', async ({
  page,
  traveler,
}) => {
  const route = routeWith(CHEAPER)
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

  await expect(page.getByRole('region', { name: 'Museum card' })).toContainText('You save ₺2,150')
  await expect(page.getByText('Buy the MüzeKart')).toBeVisible()
  await expectNoSeriousA11yViolations(page, 'route view with a museum card')
  await page.getByRole('button', { name: 'TR, Türkçe' }).click()
  await expect(page.getByRole('region', { name: 'Müze kartı' })).toContainText('tasarruf edersin')
  const width = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ])
  expect(width[0]).toBeLessThanOrEqual(width[1])
  await expectNoSeriousA11yViolations(page, 'route view with a museum card in Turkish')
})
