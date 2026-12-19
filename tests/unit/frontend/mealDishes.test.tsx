/**
 * A local dish under each meal break (CR-06, issue #178, R18; FR-37): in the chosen language, and
 * no line where the API gives no dish.
 */
import { act, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

import { chooseLanguage } from '@/i18n'
import { RouteView } from '@/routes/RouteView'

import { STORED } from './storedRoute'

afterEach(() => {
  act(() => chooseLanguage('en'))
  localStorage.clear()
})

function withDishes() {
  const route = structuredClone(STORED)
  for (const stop of route.route.days[0].stops) {
    if (stop.label === 'Lunch')
      stop.suggestion = { code: 'balik_ekmek', name: 'balık ekmek', name_en: 'fish sandwich' }
  }
  return route
}

const open = (route = withDishes()) =>
  render(
    <RouteView load={() => Promise.resolve({ ok: true, route })} save={vi.fn()} onBack={vi.fn()} />,
  )

it('names the dish under the lunch break, and nothing under a break without one', async () => {
  open()

  const lunch = await screen.findByRole('listitem', { name: 'Lunch' })
  expect(within(lunch).getByText('Dish to try: fish sandwich')).toBeInTheDocument()
  const dinner = screen.getByRole('listitem', { name: 'Dinner' })
  expect(within(dinner).queryByText(/Dish to try/)).toBeNull()
  // The cost stays the meal estimate.
  expect(within(lunch).getByText('₺800')).toBeInTheDocument()
})

it('shows the Turkish name in Turkish, also after a switch', async () => {
  open()
  await screen.findByRole('listitem', { name: 'Lunch' })

  act(() => chooseLanguage('tr'))

  const lunch = screen.getByRole('listitem', { name: 'Öğle yemeği' })
  expect(within(lunch).getByText('Önerilen lezzet: balık ekmek')).toBeInTheDocument()
})
