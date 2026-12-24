/**
 * What the traveler sees while a route is planned (WBS-3.2): the photo panel of the trip form
 * changes its photo and one line about Rotala. Tests FR-21, NFR-19, NFR-20 and NFR-31.
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import { AuthPage } from '@/auth/AuthPage'
import { saveSession } from '@/auth/session'
import { TEXTS, chooseLanguage } from '@/i18n'
import { TripForm } from '@/trip/TripForm'
import type { SubmitResult } from '@/trip/types'

import { fakeToken } from './fakeToken'

const PHOTOS = ['istanbul', 'sophia', 'galata', 'sultanahmet', 'suleymaniye-mosque']
const LINES = TEXTS.en.form.planningLines

/** Photos whose loading fails or never ends; all others load at once. */
let failing: string[]
let stalled: string[]
let requested: string[]
let reduced: boolean
let scrollTo: ReturnType<typeof vi.fn>
let animate: ReturnType<typeof vi.fn>

class FakeImage {
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  set src(src: string) {
    requested.push(src)
    if (stalled.some((name) => src.includes(name))) return
    const failed = failing.some((name) => src.includes(name))
    queueMicrotask(() => (failed ? this.onerror : this.onload)?.())
  }
}

beforeEach(() => {
  failing = []
  stalled = []
  requested = []
  reduced = false
  scrollTo = vi.fn()
  animate = vi.fn(() => ({ finished: Promise.resolve(), cancel: vi.fn() }))
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
  vi.stubGlobal('Image', FakeImage)
  vi.stubGlobal('scrollTo', scrollTo)
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: reduced && query.includes('prefers-reduced-motion'),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  // jsdom has no Web Animations; `canMove` needs them.
  Object.defineProperty(Element.prototype, 'animate', { configurable: true, value: animate })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  delete (Element.prototype as Partial<Element>).animate
  act(() => chooseLanguage('en'))
  localStorage.clear()
})

const panel = () => document.querySelector<HTMLElement>('.destination')!
/** The photo on top of the panel. */
const photo = () => {
  const src = [...panel().querySelectorAll('img')].at(-1)!.getAttribute('src')!
  return PHOTOS.find((name) => src.includes(name))
}
/** The line on the panel, if there is one. */
const line = () => panel().querySelector('.planning-line [data-on]')?.textContent
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const plan = () => fireEvent.click(screen.getByRole('button', { name: 'Plan my trip' }))

/** Presses the button; the returned functions give or refuse the answer. */
async function startPlanning() {
  let answer: (result: SubmitResult) => void = () => {}
  let fail: (error: Error) => void = () => {}
  const onSubmit = vi.fn(
    () =>
      new Promise<SubmitResult>((resolve, reject) => {
        answer = resolve
        fail = reject
      }),
  )
  const view = render(<TripForm onSubmit={onSubmit} />)
  await pass(1000) // the controls set up themselves
  const idleTimers = vi.getTimerCount() // the form's own midnight timer
  plan()
  await pass(0)
  return {
    ...view,
    onSubmit,
    idleTimers,
    answer: (result: SubmitResult) => act(async () => answer(result)),
    fail: () => act(async () => fail(new Error('unexpected'))),
  }
}

describe('the photo panel while a route is planned (FR-21)', () => {
  it('changes nothing in the first second', async () => {
    render(<TripForm onSubmit={vi.fn(() => new Promise<SubmitResult>(() => {}))} />)
    const before = panel().outerHTML

    plan()
    await pass(999)

    expect(panel().outerHTML).toBe(before)
    expect(photo()).toBe('istanbul')
    expect(line()).toBeUndefined()
    expect(requested).toEqual([])
  })

  it('starts with the cover, changes photo and line every 4 s and starts again', async () => {
    await startPlanning()
    await pass(1000)

    const seen = []
    for (let i = 0; i < 6; i++) {
      seen.push([photo(), line()])
      await pass(4000)
    }

    expect(seen).toEqual([
      ...PHOTOS.map((name, i) => [name, LINES[i]]),
      [PHOTOS[0], LINES[0]],
    ])
  })

  it('loads a photo before it shows it', async () => {
    await startPlanning()
    await pass(1000)

    expect(photo()).toBe('istanbul')
    expect(requested).toEqual([expect.stringContaining('sophia')])
  })

  it('skips a photo that does not load', async () => {
    failing = ['sophia']
    await startPlanning()
    await pass(5000)
    expect([photo(), line()]).toEqual(['galata', LINES[1]])

    await pass(16_000)
    expect(photo()).toBe('galata') // the second round leaves it out too
    expect(requested.filter((src) => src.includes('sophia'))).toHaveLength(1)
  })

  it('keeps the photo while the next one is still loading, and goes on with the lines', async () => {
    stalled = ['sophia']
    await startPlanning()
    await pass(5000)

    expect([photo(), line()]).toEqual(['istanbul', LINES[1]])
  })

  it('keeps the cover when no photo loads', async () => {
    failing = PHOTOS
    await startPlanning()
    await pass(13_000)

    expect([photo(), line()]).toEqual(['istanbul', LINES[3]])
  })

  it('stays still after a success until the route opens', async () => {
    const { answer, idleTimers } = await startPlanning()
    await pass(5000)
    await answer({ ok: true })

    expect([photo(), line()]).toEqual(['sophia', LINES[1]])
    expect(vi.getTimerCount()).toBe(idleTimers)
    await pass(10_000)
    expect([photo(), line()]).toEqual(['sophia', LINES[1]])
  })

  it('ends after a refusal, with the values and the message in place (FR-20)', async () => {
    const { answer, idleTimers } = await startPlanning()
    const budget = screen.getByLabelText('Budget (TL)')
    fireEvent.change(budget, { target: { value: '3000' } })
    await pass(5000)
    await answer({ ok: false, fieldErrors: { start_date: 'Pick a date' } })
    await pass(0) // jsdom's own timer for the moved focus

    expect([photo(), line()]).toEqual(['istanbul', undefined])
    expect(vi.getTimerCount()).toBe(idleTimers)
    expect(budget).toHaveValue('3000')
    expect(screen.getByText('Pick a date')).toBeInTheDocument()
    expect(screen.getByLabelText('Start date')).toHaveFocus()
  })

  it('ends after an exception', async () => {
    const { fail, idleTimers } = await startPlanning()
    await pass(5000)
    await fail()

    expect([photo(), line()]).toEqual(['istanbul', undefined])
    expect(vi.getTimerCount()).toBe(idleTimers)
    expect(screen.getByRole('alert')).toHaveTextContent('Something went wrong')
  })

  it('never starts for an answer within the first second', async () => {
    const { answer, idleTimers } = await startPlanning()
    await pass(600)
    await answer({ ok: false, fieldErrors: {}, message: 'No' })
    await pass(5000)

    expect([photo(), line()]).toEqual(['istanbul', undefined])
    expect(vi.getTimerCount()).toBe(idleTimers)
    expect(scrollTo).not.toHaveBeenCalled()
  })

  it('leaves no timer when the form is closed', async () => {
    const { unmount } = await startPlanning()
    await pass(5000)
    unmount()

    expect(vi.getTimerCount()).toBe(0)
  })

  it('stops while the traveler is on another page and starts again on return', async () => {
    const { rerender, onSubmit, idleTimers } = await startPlanning()
    await pass(5000)
    rerender(<TripForm onSubmit={onSubmit} shown={false} />)
    await pass(0)

    expect([photo(), line()]).toEqual(['istanbul', undefined])
    expect(vi.getTimerCount()).toBe(idleTimers)

    rerender(<TripForm onSubmit={onSubmit} shown />)
    await pass(1000)
    expect([photo(), line()]).toEqual(['istanbul', LINES[0]])
  })

  it('stops in the app when another page is opened', async () => {
    saveSession(fakeToken('owner'), 3600, 'test@example.invalid')
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
    render(<App />)
    plan()
    await pass(5000)
    expect(line()).toBe(LINES[1])

    fireEvent.click(screen.getByRole('button', { name: 'Account' }))
    await pass(0)
    expect(line()).toBeUndefined()
  })
})

describe('accessibility of the photo panel (NFR-20)', () => {
  it('keeps one photo and one line with reduced motion, without a fade', async () => {
    reduced = true
    const { idleTimers } = await startPlanning()
    await pass(1000)
    expect([photo(), line()]).toEqual(['istanbul', LINES[0]])

    await pass(30_000)
    expect([photo(), line()]).toEqual(['istanbul', LINES[0]])
    expect(vi.getTimerCount()).toBe(idleTimers)
    expect(requested).toEqual([])
    expect(animate).not.toHaveBeenCalled()
  })

  it('stops changing when the traveler switches to reduced motion', async () => {
    await startPlanning()
    await pass(5000)
    reduced = true
    await pass(20_000)

    expect([photo(), line()]).toEqual(['sophia', LINES[1]])
  })

  it('keeps the one status line and hides the changing line from screen readers', async () => {
    await startPlanning()
    await pass(5000)

    expect(screen.getAllByRole('status')).toHaveLength(1)
    expect(screen.getByRole('status')).toHaveTextContent(TEXTS.en.form.planning)
    expect(panel().querySelector('.planning-line')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByRole('button', { name: 'Plan my trip' })).toBeDisabled()
    for (const image of panel().querySelectorAll('img')) expect(image).toHaveAttribute('alt', '')
  })
})

describe('the panel above the form on a phone (NFR-19)', () => {
  const place = (top: number, position = 'relative') => {
    vi.spyOn(panel(), 'getBoundingClientRect').mockReturnValue(new DOMRect(16, top, 328, 213))
    panel().style.position = position
  }

  it('comes into view once planning takes longer than a second', async () => {
    await startPlanning()
    place(-568)
    await pass(999)
    expect(scrollTo).not.toHaveBeenCalled()

    await pass(9000)
    expect(scrollTo).toHaveBeenCalledExactlyOnceWith({ top: 0, behavior: 'smooth' })
  })

  it('comes into view without a movement with reduced motion', async () => {
    reduced = true
    await startPlanning()
    place(-568)
    await pass(1000)

    expect(scrollTo).toHaveBeenCalledExactlyOnceWith({ top: 0, behavior: 'instant' })
  })

  it.each([
    ['already in view', 84, 'relative'],
    ['beside the form, where it always stays in view', -20, 'sticky'],
  ])('does not scroll when the panel is %s', async (_, top, position) => {
    await startPlanning()
    place(top, position)
    await pass(9000)

    expect(scrollTo).not.toHaveBeenCalled()
  })
})

describe('the lines (NFR-31)', () => {
  it('are one per photo in both languages, and never claim a progress', () => {
    for (const texts of [TEXTS.en, TEXTS.tr]) {
      expect(new Set(texts.form.planningLines).size).toBe(PHOTOS.length)
      for (const text of texts.form.planningLines) {
        expect(text).toMatch(/^Rotala .+\.$/)
        expect(text).not.toMatch(/\d|%|…|\bnow\b|şu an|şimdi|yor\b/i)
      }
    }
  })

  it('are in Turkish on a Turkish page', async () => {
    await startPlanning()
    act(() => chooseLanguage('tr'))
    await pass(1000)

    expect(line()).toBe(TEXTS.tr.form.planningLines[0])
  })
})

it('leaves the login page as it was', async () => {
  render(<AuthPage submit={vi.fn()} onAuthenticated={vi.fn()} />)
  await pass(10_000)

  expect([...panel().children].map((child) => child.className || child.tagName)).toEqual([
    'IMG',
    'destination-content',
  ])
  expect(photo()).toBe('galata')
  expect(line()).toBeUndefined()
})
