/** The weather credit of the privacy notice links its sources and the licence (CR-22, EI-10). */
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'

import { DataPrivacy } from '@/account/DataPrivacy'
import { AuthPage } from '@/auth/AuthPage'
import { chooseLanguage, type Language } from '@/i18n'
import { en } from '@/i18n/en'
import { tr } from '@/i18n/tr'

const LINKS = [
  ['Open-Meteo.com', 'https://open-meteo.com/'],
  ['MET Norway', 'https://www.met.no/en'],
  ['CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'],
]

afterEach(() => act(() => chooseLanguage('en')))

const linksIn = (place: Element) =>
  [...place.querySelectorAll('a')].map((link) => [link.textContent, link.getAttribute('href')])

it.each<[Language, string[]]>([
  ['en', en.auth.privacy],
  ['tr', tr.auth.privacy],
])('links the weather sources and the licence on both pages, in %s', async (language, texts) => {
  act(() => chooseLanguage(language))
  const account = render(<DataPrivacy />)
  const inAccount = account.container.querySelector('.data-notice')!
  expect(linksIn(inAccount)).toEqual(LINKS)
  // The words of the notice stay as they are.
  expect([...inAccount.querySelectorAll('p')].map((p) => p.textContent)).toEqual(texts)
  account.unmount()

  const { container } = render(<AuthPage submit={vi.fn()} onAuthenticated={vi.fn()} />)
  const { registerTab } = (language === 'en' ? en : tr).auth
  await userEvent.setup().click(screen.getByRole('tab', { name: registerTab }))
  const notice = container.querySelector('.privacy')!
  expect(linksIn(notice)).toEqual(LINKS)
  expect([...notice.querySelectorAll('p')].map((p) => p.textContent)).toEqual(texts)
})
