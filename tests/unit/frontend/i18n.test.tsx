/**
 * The interface in English and Turkish (#175, R15; NFR-31): both text files, messages that are
 * already on the page, the switch, and every page without an English text left in Turkish.
 */
import { readFileSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'

import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { saveSession } from '@/auth/session'
import { TEXTS, chooseLanguage, language, messageText, placeName } from '@/i18n'
import { apiMessages, en } from '@/i18n/en'
import { tr } from '@/i18n/tr'
import { RouteView } from '@/routes/RouteView'
import { changeText, noticeText, rejectionText } from '@/routes/textEditCopy'
import { WARNING_TEXTS, warningText } from '@/routes/warnings'
import { formatDay, formatLira } from '@/trip/summary'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

import { fakeToken } from './fakeToken'
import { STORED, STRAINED } from './storedRoute'

beforeEach(() => void vi.stubGlobal('scrollTo', vi.fn()))
afterEach(() => {
  vi.unstubAllGlobals()
  act(() => chooseLanguage('en'))
  localStorage.clear()
})

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** Every entry as [path, text or function]. */
function entries(value: unknown, path = ''): [string, unknown][] {
  return value && typeof value === 'object'
    ? Object.entries(value).flatMap(([key, inner]) => entries(inner, `${path}.${key}`))
    : [[path, value]]
}
/** English texts that read the same in Turkish are no sign of a missing translation. */
const ENGLISH = new Set(
  entries(en)
    .filter(
      ([path, text]) =>
        typeof text === 'string' && !entries(tr).some(([p, t]) => p === path && t === text),
    )
    .map(([, text]) => (text as string).trim()),
)

/** What a traveler reads or hears: texts, accessible names and placeholders. */
function shownTexts(): string[] {
  const shown: string[] = []
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) shown.push(walker.currentNode.textContent!.trim())
  for (const node of document.body.querySelectorAll('[aria-label],[placeholder],[title]'))
    for (const name of ['aria-label', 'placeholder', 'title'])
      shown.push(node.getAttribute(name)?.trim() ?? '')
  return shown.filter(Boolean)
}
const expectNoEnglish = () => expect(shownTexts().filter((text) => ENGLISH.has(text))).toEqual([])

describe('the two text files', () => {
  it('have every text in both languages', () => {
    const shape = (texts: unknown) => entries(texts).map(([path, v]) => [path, typeof v])
    expect(shape(tr)).toEqual(shape(en))
    for (const [path, text] of [...entries(en), ...entries(tr)])
      if (typeof text === 'string') expect(text.trim(), path).not.toBe('')
  })

  it('show no code, internal name or stack trace (NFR-18)', () => {
    const internal =
      /\b[A-Za-z]+_\w+|\b[45]\d\d\b|\b(Exception|Traceback|null|undefined|NaN|HTTP)\b/
    for (const [path, text] of [...entries(en), ...entries(tr)])
      if (typeof text === 'string') expect(text, path).not.toMatch(internal)
  })

  it('keep the values of each message', () => {
    const values = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort()
    for (const key of Object.keys(en.messages) as (keyof typeof en.messages)[])
      expect(values(tr.messages[key]), key).toEqual(values(en.messages[key]))
  })

  it('know the messages as the API sends them', () => {
    // The API's texts are in the Python sources, sometimes split over two lines.
    const files = (dir: string): string[] =>
      readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
        entry.isDirectory()
          ? files(resolve(dir, entry.name))
          : entry.name.endsWith('.py')
            ? [resolve(dir, entry.name)]
            : [],
      )
    const source = files(resolve(process.cwd(), '../backend/app'))
      .map((path) => readFileSync(path, 'utf8'))
      .join('\n')
      .replace(/"\s*\n\s*f?"/g, '')
    for (const [key, text] of Object.entries(apiMessages))
      for (const part of text.split(/\{\w+\}/).filter((p) => p.trim().length > 2))
        expect(source.includes(part), `${key}: ${part}`).toBe(true)
  })
})

describe('texts in Turkish', () => {
  beforeEach(() => act(() => chooseLanguage('tr')))

  it('shows a kept message with its values', () => {
    expect(messageText('The start date cannot be in the past')).toBe(
      'Başlangıç tarihi geçmişte olamaz',
    )
    expect(
      messageText(
        'You have planned 5 routes today. You can plan again after midnight, Istanbul time.',
      ),
    ).toBe(
      'Bugün 5 rota planladın. İstanbul saatiyle gece yarısından sonra tekrar planlayabilirsin.',
    )
    expect(messageText('Too many failed logins. Try again in 1 minute.')).toContain(
      '1 dakika sonra',
    )
    const tooLong = (days: string) =>
      messageText(
        `This change would make day ${days} end after the next night, so it is not stored`,
      )
    expect(tooLong('2')).toBe(
      'Bu değişiklikle 2. gün ertesi geceden sonra bitecekti, bu yüzden kaydedilmedi',
    )
    expect(tooLong('2, 3')).toContain('2. ve 3. gün ertesi')
    expect(tooLong('1, 2, 3')).toContain('1., 2. ve 3. gün ertesi')
    // The licence credit of the map (FR-57): "katkıda bulunanlar" after the ©.
    expect(tr.common.osmContributors).toBe('OpenStreetMap katkıda bulunanlar')
  })

  it('shows an unknown message as it came', () => {
    expect(messageText('Something new. Read me.')).toBe('Something new. Read me.')
  })

  it('has its own text for every warning and edit', () => {
    for (const code of Object.keys(WARNING_TEXTS)) {
      const text = warningText({ code })
      expect(text, code).not.toBe(WARNING_TEXTS[code])
      expect(text, code).not.toBe(tr.warningOther)
    }
    expect(changeText({ type: 'set_budget', budget_try: '8000.00' })).toBe('Yeni bütçe: ₺8.000.')
    expect(changeText({ type: 'add_place', place_name: 'Galata Kulesi', day: 2 })).toBe(
      'Galata Kulesi 2. güne eklendi.',
    )
    expect(noticeText({ code: 'day_full', day: 1 })).toBe('1. gün dolu, başka yer eklenemez.')
    expect(
      rejectionText({
        status: 'rejected',
        reason: 'unknown_place',
        place_name: 'Atlantis',
        supported_changes: [],
      }),
    ).toContain('“Atlantis” adında bir yer bulunamadı')
  })

  it('writes days and lira the Turkish way, and place names in Turkish', () => {
    expect(formatDay(new Date(2026, 11, 26))).toBe('26 Ara Cmt')
    expect(formatLira(15000.5)).toBe('₺15.000,50')
    expect(placeName({ name: 'Galata Kulesi', name_en: 'Galata Tower' })).toBe('Galata Kulesi')
  })
})

describe('the language switch', () => {
  const choose = (name: string) => screen.getByRole('button', { name })

  it('changes the page, the document and the stored choice', async () => {
    const user = userEvent.setup()
    render(<App />)
    expect(choose('EN, English')).toHaveAttribute('aria-pressed', 'true')

    await user.click(choose('TR, Türkçe'))

    expect(screen.getByRole('heading', { name: 'Tekrar hoş geldin' })).toBeInTheDocument()
    expect(document.documentElement.lang).toBe('tr')
    expect(localStorage.getItem('rotala.language')).toBe('tr')
    expectNoEnglish()

    await user.click(screen.getByRole('tab', { name: 'Kayıt ol' }))
    expect(screen.getByText(/5. maddesinin 2. fıkrasının \(c\) bendi/)).toBeInTheDocument()
    expectNoEnglish()
  })

  it('goes back to English with the same page, values and messages', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({
      ok: false,
      fieldErrors: { start_date: 'The start date cannot be in the past' },
    })
    act(() => chooseLanguage('tr'))
    render(<TripForm onSubmit={onSubmit} />)
    await user.type(screen.getByLabelText('Bütçe (TL)'), '15000,50')
    await user.click(screen.getByRole('button', { name: 'Gezimi planla' }))
    await screen.findByText('Başlangıç tarihi geçmişte olamaz')

    act(() => chooseLanguage('en'))

    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('15000,50')
    expect(screen.getByText('The start date cannot be in the past')).toBeInTheDocument()
    expect(screen.getByText('₺15,000.50')).toBeInTheDocument()
    expect(document.documentElement.lang).toBe('en')
    expect(localStorage.getItem('rotala.language')).toBe('en')
  })

  it('is still Turkish after a reload', async () => {
    localStorage.setItem('rotala.language', 'tr')
    vi.resetModules()
    const reloaded = await import('@/i18n')

    expect(reloaded.language()).toBe('tr')
    expect(document.documentElement.lang).toBe('tr')
  })

  it('follows a change in another tab', () => {
    render(<App />)
    localStorage.setItem('rotala.language', 'tr')
    act(() => void window.dispatchEvent(new StorageEvent('storage', { key: 'rotala.language' })))

    expect(language()).toBe('tr')
    expect(screen.getByRole('heading', { name: 'Tekrar hoş geldin' })).toBeInTheDocument()
  })

  it('works for the page when the browser blocks storage', () => {
    const blocked = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    render(<App />)
    act(() => chooseLanguage('tr'))
    blocked.mockRestore()

    expect(screen.getByRole('heading', { name: 'Tekrar hoş geldin' })).toBeInTheDocument()
  })

  it('keeps what was typed and translates the errors already shown', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({
      ok: false,
      fieldErrors: { start_date: 'The start date cannot be in the past', pace: 'Field required' },
      message: 'Something went wrong. Please try again.',
    })
    render(<TripForm onSubmit={onSubmit} />)
    await user.type(screen.getByLabelText('Start date'), '2026-12-01')
    await user.type(screen.getByLabelText('Budget (TL)'), '3000,50')
    await user.click(screen.getByLabelText('Museums'))
    await user.click(screen.getByLabelText('Economy'))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await screen.findByText('Choose a pace')

    act(() => chooseLanguage('tr'))

    expect(screen.getByLabelText('Başlangıç tarihi')).toHaveValue('2026-12-01')
    expect(screen.getByLabelText('Başlangıç tarihi')).toHaveAccessibleDescription(
      'Başlangıç tarihi geçmişte olamaz',
    )
    expect(screen.getByLabelText('Bütçe (TL)')).toHaveValue('3000,50')
    expect(screen.getByLabelText('Müzeler')).toBeChecked()
    expect(screen.getByLabelText('Ekonomik')).toBeChecked()
    expect(screen.getByText('Bir tempo seç')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Bir şeyler ters gitti')
    expect(onSubmit).toHaveBeenCalledTimes(1)
    expectNoEnglish()
  })
})

describe('every page in Turkish', () => {
  beforeEach(() => act(() => chooseLanguage('tr')))

  it.each([
    ['a saved route', STORED],
    ['a strained draft', STRAINED],
  ])('shows %s without an English text', async (_, route) => {
    const user = userEvent.setup()
    render(
      <RouteView
        load={() => Promise.resolve({ ok: true, route })}
        save={vi.fn()}
        onBack={vi.fn()}
      />,
    )
    expect(await screen.findByRole('button', { name: 'Rotalarıma dön' })).toBeInTheDocument()
    await screen.findByRole('tablist', { name: 'Günler' })
    expect(screen.getAllByText('Öğle yemeği').length).toBeGreaterThan(0)
    for (const tab of screen.getAllByRole('tab'))
      expect(tab.getAttribute('aria-label')).toContain(tab.textContent!.trim())
    expectNoEnglish()

    await user.click(screen.getByLabelText('Bir değişiklik yaz'))
    await user.click(screen.getByRole('button', { name: 'Müze olmasın' }))
    expect(screen.getByLabelText('Bir değişiklik yaz')).toHaveValue('Müze olmasın')
    expectNoEnglish()

    await user.click(screen.getByRole('button', { name: 'Yer ekle' }))
    expect(screen.getByLabelText('Veya bir kategori seç')).toBeInTheDocument()
    expectNoEnglish()
  })

  it('shows the details of a visit without an English text', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          json(200, {
            place_id: 11,
            day_number: 1,
            position: 1,
            date: STORED.trip.start_date,
            arrival_minute: 546,
            departure_minute: 591,
            planned_cost_try: '0',
            website: 'https://example.org',
            address: 'Example square',
            hours: {
              status: 'verified',
              source_url: 'https://example.org/hours',
              visit_status: 'open',
              intervals: [{ opens_minute: 540, closes_minute: 1080, last_entry_minute: 1020 }],
            },
            current_fee: {
              amount_try: '1500',
              synthetic: true,
              assumed_free: false,
              source_url: 'https://example.org/fees',
            },
          }),
        ),
      ),
    )
    saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(
      <RouteView
        load={() => Promise.resolve({ ok: true, route: STORED })}
        save={vi.fn()}
        onBack={vi.fn()}
      />,
    )
    await user.click(await screen.findByRole('button', { name: 'Sultan Ahmet Camii: ayrıntılar' }))
    const dialog = within(await screen.findByRole('dialog'))

    expect(await dialog.findByText('Example square')).toBeInTheDocument()
    expect(dialog.getByText(/Ziyaret saatinde açık/)).toBeInTheDocument()
    expect(dialog.getByText(/₺1\.500/)).toBeInTheDocument()
    expectNoEnglish()
  })

  it('names the pins of the map again when the language changes', async () => {
    act(() => chooseLanguage('en'))
    render(
      <RouteView
        load={() => Promise.resolve({ ok: true, route: STORED })}
        save={vi.fn()}
        onBack={vi.fn()}
      />,
    )
    const map = await screen.findByRole('region', { name: 'Map of day 1' })
    // Leaflet draws the pins in a passive effect, after the region has mounted.
    expect(await within(map).findAllByLabelText(/^1\. Select /)).toHaveLength(1)

    act(() => chooseLanguage('tr'))

    expect(within(map).queryAllByLabelText(/Select/)).toHaveLength(0)
    expect(within(map).getAllByLabelText(/^1\. .+: seç$/)).toHaveLength(1)
  })

  it('shows My routes and the account without an English text', async () => {
    const user = userEvent.setup()
    const row = {
      id: STORED.id,
      title: null,
      start_date: STORED.trip.start_date,
      day_count: 2,
      updated_at: '2026-11-24T10:00:00Z',
      version: 1,
    }
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(json(200, { saved: [], drafts: [row] }))),
    )
    saveSession(fakeToken('elena-id'), 3600, 'elena@example.com')
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Rotalarım' }))
    expect(await screen.findByRole('heading', { name: 'Taslaklar' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Rota işlemleri' }))
    await user.click(screen.getByRole('button', { name: 'Sil' }))
    expect(screen.getByText('“Taslak” silinsin mi? Bu işlem geri alınamaz.')).toBeInTheDocument()
    expectNoEnglish()

    await user.click(screen.getByRole('button', { name: 'Hesap' }))
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Hesabı sil' })).toBeInTheDocument(),
    )
    expectNoEnglish()
  })
})

it('offers exactly two languages', () => {
  expect(Object.keys(TEXTS)).toEqual(['en', 'tr'])
})
