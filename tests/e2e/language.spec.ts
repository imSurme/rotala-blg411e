/**
 * The interface in Turkish at every width (#175, R15; NFR-19, NFR-20, NFR-31). Turkish words are
 * longer, so each page is checked for horizontal scrolling and for labels that do not fit.
 */
import type { Page } from '@playwright/test'

import { STORED } from '../unit/frontend/storedRoute'
import { expect, expectNoSeriousA11yViolations, istanbulDate, logIn, test } from './helpers'

async function checkPage(page: Page, where: string) {
  await expectNoSeriousA11yViolations(page, where)
  // The text itself is measured: the glass behind a button is wider than the button on purpose.
  // A button grows to a longer label in 300 ms, so this waits until everything fits.
  const textsOutside = () =>
    page
      .locator('button:visible, .language-switch:visible, h1:visible, h2:visible')
      .evaluateAll((boxes) =>
        boxes.flatMap((box) => {
          const outer = box.getBoundingClientRect()
          const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
          const outside: string[] = []
          while (walker.nextNode()) {
            const node = walker.currentNode
            const holder = node.parentElement!
            if (!node.textContent?.trim() || holder.closest('.sr-only, .visually-hidden')) continue
            if (getComputedStyle(holder).visibility === 'hidden') continue
            const range = document.createRange()
            range.selectNodeContents(node)
            const inner = range.getBoundingClientRect()
            if (inner.left < outer.left - 1 || inner.right > outer.right + 1)
              outside.push(node.textContent)
          }
          return outside
        }),
      )
  await expect.poll(textsOutside, `${where}: labels that do not fit`).toEqual([])
}

test('every page works in Turkish, and the choice outlives a reload', async ({
  page,
  traveler,
}) => {
  const route = { ...STORED, trip: { ...STORED.trip, start_date: istanbulDate(7) } }
  await page.route('**/api/v1/routes**', (r) =>
    r.fulfill({
      json: new URL(r.request().url()).pathname.endsWith('/routes')
        ? {
            saved: [{ ...route, ...route.trip }],
            drafts: [{ ...route, ...route.trip, id: 'd', title: null }],
          }
        : route,
    }),
  )
  await logIn(page, traveler.email)
  await page.getByLabel('Budget (TL)').fill('15000,50')
  await page.getByLabel('Museums').check()
  await page.getByRole('button', { name: 'TR, Türkçe' }).click()

  await expect(page.getByLabel('Bütçe (TL)')).toHaveValue('15000,50')
  await expect(page.getByLabel('Müzeler')).toBeChecked()
  await expect(page.locator('html')).toHaveAttribute('lang', 'tr')
  await checkPage(page, 'trip form')

  await page.getByRole('button', { name: 'Rotalarım' }).click()
  await expect(page.getByRole('heading', { name: 'Kayıtlı rotalar' })).toBeVisible()
  await checkPage(page, 'saved routes')

  await page.getByRole('button', { name: 'Aç', exact: true }).first().click()
  await expect(page.getByText('Öğle yemeği').first()).toBeVisible()
  await checkPage(page, 'route view')
  await page.getByLabel('Bir değişiklik yaz').click()
  await expect(page.getByRole('button', { name: 'Müze olmasın' })).toBeVisible()
  await checkPage(page, 'text editor')
  await page.keyboard.press('Escape')

  await page.reload()
  await page.getByRole('button', { name: 'Hesap', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Hesabı sil' })).toBeVisible()
  await checkPage(page, 'account')
  await page.getByRole('button', { name: 'Çıkış yap' }).click()
  await page.getByRole('tab', { name: 'Kayıt ol' }).click()
  await expect(page.getByRole('heading', { name: 'Aydınlatma metni' })).toBeVisible()
  await checkPage(page, 'registration')
})
