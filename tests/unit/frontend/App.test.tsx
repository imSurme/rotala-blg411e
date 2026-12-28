/**
 * The app shell: login page, trip form, account page and the session shared by the browser's tabs
 * (WBS-2.3), and opening the new route after planning (WBS-3.2). Tests FR-13, FR-14, FR-17, NFR-15
 * and US-07; UC-02 A3 and UC-03 step 9.
 */
import { act, render, screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '@/App'
import {
  clearSession,
  currentSession,
  endSessionOf,
  logOutEverywhere,
  saveSession,
} from '@/auth/session'

import { fakeToken } from './fakeToken'
import { STORED } from './storedRoute'

// Public transport suggestions (FR-69) are tested in transit.test.tsx; here they never answer, so
// the page asks the API for nothing else than these tests expect.
vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) })) // tested in streetPaths.test.tsx

// The sections of the account page ask the API when it opens; they have their own tests.
vi.mock('@/account/AccountSections', () => ({ AccountSections: () => null }))
vi.mock('@/account/usePreferences', () => ({ usePreferences: () => [undefined, () => {}] }))

const SUMMARY = {
  id: STORED.id,
  title: STORED.title,
  start_date: STORED.trip.start_date,
  day_count: STORED.trip.day_count,
  updated_at: STORED.updated_at,
  version: STORED.version,
}

const ELENA = fakeToken('elena-id')
const CANER = fakeToken('caner-id')

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
let scrollTo: ReturnType<typeof vi.fn>

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  scrollTo = vi.fn() // jsdom has no layout: only the call can be checked
  vi.stubGlobal('scrollTo', scrollTo)
})

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '')
})

const routeRequests = () =>
  fetchMock.mock.calls.filter(([url, init]) => url === '/api/v1/routes' && init?.method === 'POST')
const tripForm = () => screen.getByLabelText('Budget (TL)').closest('main')!

async function logInAs(
  user: ReturnType<typeof userEvent.setup>,
  token: string,
  email = 'someone@example.com',
) {
  fetchMock.mockResolvedValueOnce(
    json(200, { access_token: token, token_type: 'bearer', expires_in: 3600 }),
  )
  await user.type(screen.getByLabelText('E-mail address'), email)
  await user.type(screen.getByLabelText('Password'), 'correct horse battery')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
}

/** Another tab of the same browser logs in (or out with `null`). */
function otherTab(token: string | null) {
  act(() => {
    if (token) {
      const userId = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub
      localStorage.setItem(
        'rotala.session',
        JSON.stringify({
          token,
          userId,
          email: `${userId}@example.com`,
          expiresAt: Date.now() + 3_600_000,
        }),
      )
    } else localStorage.removeItem('rotala.session')
    window.dispatchEvent(new StorageEvent('storage', { key: 'rotala.session' }))
  })
}

describe('App', () => {
  it('asks a guest to log in first and then opens "My routes" (FR-14, UC-02)', async () => {
    const user = userEvent.setup()
    render(<App />)

    expect(screen.queryByLabelText('Start date')).not.toBeInTheDocument()
    fetchMock
      .mockResolvedValueOnce(
        json(200, { access_token: ELENA, token_type: 'bearer', expires_in: 3600 }),
      )
      .mockResolvedValueOnce(json(200, { saved: [], drafts: [] }))
    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'My routes' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    const list = fetchMock.mock.calls.find(
      ([url, init]) => url === '/api/v1/routes' && init?.method === 'GET',
    )
    expect(new Headers(list?.[1]?.headers).get('Authorization')).toBe(`Bearer ${ELENA}`)
  })

  it('opens the trip form after registering (UC-01)', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('tab', { name: 'Register' }))
    fetchMock.mockResolvedValueOnce(
      json(201, { access_token: ELENA, token_type: 'bearer', expires_in: 3600 }),
    )

    await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByLabelText('Start date')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Plan a trip' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('moves between the pages from the header, and an empty list leads to the trip form', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    fetchMock.mockResolvedValueOnce(json(200, { saved: [], drafts: [] }))

    await user.click(screen.getByRole('button', { name: 'My routes' }))
    expect(await screen.findByText('No saved routes yet.')).toBeInTheDocument()
    expect(screen.getByLabelText('Budget (TL)')).not.toBeVisible()
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Plan a trip' }))

    expect(screen.getByLabelText('Budget (TL)')).toBeVisible()
  })

  it('names the open page in the title of the browser tab (WCAG 2.4.2)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await waitFor(() => expect(document.title).toBe('Plan a trip · Rotala'))
    fetchMock.mockResolvedValueOnce(json(200, { saved: [SUMMARY], drafts: [] }))

    await user.click(screen.getByRole('button', { name: 'My routes' }))
    await waitFor(() => expect(document.title).toBe('My routes · Rotala'))
    fetchMock.mockResolvedValueOnce(json(200, STORED))
    await user.click(await screen.findByRole('button', { name: 'Open' }))
    await screen.findByRole('heading', { level: 1, name: STORED.title! })
    await waitFor(() => expect(document.title).toBe(`${STORED.title} · Rotala`))
    await user.click(screen.getByRole('button', { name: 'Account' }))
    await waitFor(() => expect(document.title).toBe('Account · Rotala'))
    await user.click(screen.getByRole('button', { name: 'Log out' }))
    await waitFor(() => expect(document.title).toBe('Log in · Rotala'))
  })

  it('asks for a new login when the list is answered with 401', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))

    await user.click(screen.getByRole('button', { name: 'My routes' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Your session has ended.')
  })

  it('sends the trip request with the token of the login (FR-14)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    const unavailable =
      'Rotala could not plan a route right now. Please try again in a few minutes.'
    fetchMock.mockResolvedValueOnce(json(503, { detail: unavailable }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(new Headers(routeRequests()[0][1]?.headers).get('Authorization')).toBe(`Bearer ${ELENA}`)
    expect(await screen.findByRole('alert')).toHaveTextContent(unavailable)
    expect(screen.getByLabelText('Budget (TL)')).toBeVisible()
  })

  it('opens the new draft in the route view after planning (FR-27, WBS-3.2)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    fetchMock.mockResolvedValueOnce(json(201, STORED)).mockResolvedValueOnce(json(200, STORED))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(
      await screen.findByRole('heading', { name: 'Cultural Istanbul', level: 1 }),
    ).toBeInTheDocument()
    const opened = fetchMock.mock.calls.find(([url]) => url === `/api/v1/routes/${STORED.id}`)
    expect(new Headers(opened?.[1]?.headers).get('Authorization')).toBe(`Bearer ${ELENA}`)
    expect(screen.getByRole('button', { name: 'My routes' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByLabelText('Budget (TL)')).not.toBeVisible()
  })

  it('opens My routes, where the new draft is listed, when the answer has no readable id', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    fetchMock
      .mockResolvedValueOnce(json(201, {}))
      .mockResolvedValueOnce(json(200, { saved: [], drafts: [{ ...SUMMARY, title: null }] }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
  })

  describe("the browser's Back and Forward (NFR-17)", () => {
    // At the end of the history, so no test counts the later pages of the one before.
    beforeEach(() => history.pushState(null, ''))

    async function go(to: 'back' | 'forward') {
      let moved = false
      await act(
        () =>
          new Promise<void>((resolve) => {
            const giveUp = setTimeout(resolve, 500)
            window.addEventListener(
              'popstate',
              () => {
                clearTimeout(giveUp)
                moved = true
                resolve()
              },
              { once: true },
            )
            history[to]()
          }),
      )
      expect(moved, 'the browser had a page to go to').toBe(true)
    }
    const answerRoutes = () =>
      fetchMock.mockImplementation(async (url) =>
        String(url).endsWith('/routes')
          ? json(200, { saved: [SUMMARY], drafts: [] })
          : json(200, STORED),
      )
    const page = () => document.querySelector('nav [aria-current="page"]')?.textContent

    it('return to the list, to the form with what was typed, and to the route again', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      answerRoutes()
      const user = userEvent.setup()
      render(<App />)
      await user.type(screen.getByLabelText('Budget (TL)'), '3000')
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      await user.click(await screen.findByRole('button', { name: 'Open' }))
      await screen.findByRole('heading', { level: 1, name: STORED.title! })

      await go('back')
      expect(screen.getByRole('heading', { level: 1, name: 'My routes' })).toBeInTheDocument()
      await go('back')
      expect(screen.getByLabelText('Budget (TL)')).toBeVisible()
      expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
      await go('forward')
      await go('forward')
      expect(
        await screen.findByRole('heading', { level: 1, name: STORED.title! }),
      ).toBeInTheDocument()
    })

    it('make one entry for each page, and none for the login or the same page', async () => {
      answerRoutes()
      const user = userEvent.setup()
      render(<App />)
      const before = history.length
      await logInAs(user, ELENA)
      await screen.findByRole('button', { name: 'Open' })
      expect(page()).toBe('My routes')
      expect(history.length).toBe(before)

      await user.click(screen.getByRole('button', { name: 'My routes' }))
      expect(history.length).toBe(before)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      expect(history.length).toBe(before + 1)
    })

    it('add no entry after a reload', () => {
      history.replaceState(
        { rotala: { owner: 'elena-id', view: 'account', openId: null } },
        '',
      )
      const before = history.length
      saveSession(ELENA, 3600, 'elena@example.com')
      render(<App />)

      expect(page()).toBe('Plan a trip')
      expect(history.length).toBe(before)
      expect(history.state.rotala.view).toBe('trip')
    })

    it("never open another account's page or route (NFR-15)", async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      answerRoutes()
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      await user.click(await screen.findByRole('button', { name: 'Open' }))
      await screen.findByRole('heading', { level: 1, name: STORED.title! })
      await user.click(screen.getByRole('button', { name: 'Account' }))
      await user.click(screen.getByRole('button', { name: 'Log out' }))
      await logInAs(user, CANER)
      answerRoutes()
      await user.click(screen.getByRole('button', { name: 'Account' }))
      await go('back')
      expect(page()).toBe('My routes')
      fetchMock.mockClear()

      await go('back') // Elena's route

      expect(page()).toBe('My routes')
      expect(fetchMock.mock.calls.some(([url]) => String(url).includes(STORED.id))).toBe(false)
    })

    it.each([
      { owner: 'elena-id', view: 'settings', openId: null },
      { owner: 'elena-id', view: 'routes', openId: 7 },
    ])('stay on the open page for an entry this version does not know: %o', async (entry) => {
      history.replaceState({ rotala: entry }, '')
      history.pushState(null, '')
      saveSession(ELENA, 3600, 'elena@example.com')
      answerRoutes()
      render(<App />)
      expect(page()).toBe('Plan a trip')

      await go('back')

      expect(page()).toBe('Plan a trip')
      expect(history.state.rotala.view).toBe('trip')
    })

    it('show nothing while nobody is logged in', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      answerRoutes()
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      await user.click(screen.getByRole('button', { name: 'Account' }))
      await user.click(screen.getByRole('button', { name: 'Log out' }))
      fetchMock.mockClear()

      await go('back')

      expect(history.state.rotala.view).toBe('routes')
      expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
      expect(screen.queryByRole('navigation', { name: 'Pages' })).not.toBeInTheDocument()
      expect(fetchMock).not.toHaveBeenCalled()
    })

    it('stay in step when the traveler went back on the login page', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      fetchMock.mockResolvedValue(json(401, { detail: 'Not authenticated' }))
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Delete my account' }))
      await screen.findByRole('tab', { name: 'Log in' })
      await go('back')
      expect(history.state.rotala.view).toBe('trip')
      const entries = history.length

      await logInAs(user, ELENA, 'elena@example.com')
      await screen.findByRole('heading', { name: 'Account' })

      expect(history.state.rotala.view).toBe('account')
      expect(history.length).toBe(entries)
      await go('forward') // the login took the place of the entry and dropped none after it
    })
  })

  it("lets a late answer open nothing for another account's login", async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    let answer: (response: Response) => void = () => {}
    fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    otherTab(CANER)
    await act(async () => answer(json(201, STORED)))

    expect(fetchMock.mock.calls.some(([url]) => url === `/api/v1/routes/${STORED.id}`)).toBe(false)
    expect(screen.getByLabelText('Budget (TL)')).toBeVisible()
  })

  it('logs out: the token is gone, the form too, and the login page shows (FR-13)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')

    await user.click(screen.getByRole('button', { name: 'Account' }))
    await user.click(screen.getByRole('button', { name: 'Log out' }))

    expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Budget (TL)')).not.toBeInTheDocument()
    expect(localStorage.length).toBe(0)
  })

  it('keeps the entered trip, hidden, until the same traveler logs in again (UC-02 A3)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Your session has ended. Log in again to continue.',
    )
    expect(tripForm()).not.toBeVisible()
    expect(localStorage.length).toBe(0)

    await logInAs(user, ELENA)

    expect(tripForm()).toBeVisible()
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
    expect(routeRequests()).toHaveLength(1)
  })

  it("never shows one traveler's trip to another account after a session ends (NFR-15)", async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    await logInAs(user, CANER)

    expect(await screen.findByLabelText('Budget (TL)')).toHaveValue('')
  })

  it('follows a login of another account in another tab with a fresh form', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')

    otherTab(CANER)

    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('')
    fetchMock.mockResolvedValueOnce(json(501, { detail: 'Route planning is not available yet.' }))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    expect(new Headers(routeRequests()[0][1]?.headers).get('Authorization')).toBe(`Bearer ${CANER}`)
  })

  it('follows a log out in another tab', () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    render(<App />)

    otherTab(null)

    expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
  })

  it('lets a late 401 end only the session that sent the request', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    let answer: (response: Response) => void = () => {}
    fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    otherTab(CANER)
    await act(async () => answer(json(401, { detail: 'Not authenticated' })))

    expect(currentSession()?.userId).toBe('caner-id')
    expect(screen.queryByRole('tab', { name: 'Log in' })).not.toBeInTheDocument()
  })

  describe('the page after a login (UC-01, UC-02)', () => {
    /** Elena's session ends while the account page is open, and the login page shows. */
    async function elenasSessionEndsOnTheAccountPage(user: ReturnType<typeof userEvent.setup>) {
      saveSession(ELENA, 3600, 'elena@example.com')
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      otherTab(null)
      expect(screen.getByRole('status')).toHaveTextContent('Your session has ended.')
    }

    it('opens the trip form after a registration, also after an ended session (UC-01)', async () => {
      const user = userEvent.setup()
      await elenasSessionEndsOnTheAccountPage(user)
      await user.click(screen.getByRole('tab', { name: 'Register' }))
      fetchMock.mockResolvedValueOnce(
        json(201, { access_token: CANER, token_type: 'bearer', expires_in: 3600 }),
      )

      await user.type(screen.getByLabelText('E-mail address'), 'caner@example.com')
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Create account' }))

      expect(await screen.findByLabelText('Start date')).toBeVisible()
      expect(screen.getByRole('button', { name: 'Plan a trip' })).toHaveAttribute(
        'aria-current',
        'page',
      )
    })

    it("opens My routes for another account, not the last account's page (UC-02)", async () => {
      const user = userEvent.setup()
      await elenasSessionEndsOnTheAccountPage(user)
      fetchMock.mockResolvedValue(json(200, { saved: [], drafts: [] })) // the list, after the login

      await logInAs(user, CANER, 'caner@example.com')

      expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
    })

    it('returns the same account to the page it was on (UC-02 A3)', async () => {
      const user = userEvent.setup()
      await elenasSessionEndsOnTheAccountPage(user)

      await logInAs(user, ELENA, 'elena@example.com')

      expect(await screen.findByRole('heading', { name: 'Account' })).toBeInTheDocument()
    })
  })

  describe('after planning a trip (UC-03 step 9)', () => {
    const DRAFT = { ...STORED, title: null, status: 'draft' }
    const openedRoutes = () =>
      fetchMock.mock.calls.filter(([url]) => String(url).startsWith('/api/v1/routes/'))

    /** Sends the trip form; the returned function gives the API's answer. */
    async function planWithoutAnswer(user: ReturnType<typeof userEvent.setup>) {
      saveSession(ELENA, 3600, 'elena@example.com')
      render(<App />)
      let answer: (response: Response) => void = () => {}
      fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
      await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
      return (response: Response) => act(async () => answer(response))
    }

    it('opens the new draft in the route view, at the top of the page', async () => {
      const user = userEvent.setup()
      const answer = await planWithoutAnswer(user)
      fetchMock.mockResolvedValueOnce(json(200, DRAFT))
      expect(scrollTo).not.toHaveBeenCalled()

      await answer(json(201, DRAFT))

      expect(scrollTo).toHaveBeenCalledExactlyOnceWith(0, 0)

      expect(await screen.findByRole('heading', { name: 'Draft', level: 1 })).toBeInTheDocument()
      expect(openedRoutes().map(([url]) => url)).toEqual([`/api/v1/routes/${STORED.id}`])
      expect(new Headers(openedRoutes()[0][1]?.headers).get('Authorization')).toBe(
        `Bearer ${ELENA}`,
      )
      expect(tripForm()).not.toBeVisible()
      expect(screen.getByRole('button', { name: 'My routes' })).toHaveAttribute(
        'aria-current',
        'page',
      )
    })

    it('opens My routes, where the draft is listed, when the answer does not name it', async () => {
      const user = userEvent.setup()
      const answer = await planWithoutAnswer(user)
      fetchMock.mockResolvedValueOnce(
        json(200, { saved: [], drafts: [{ ...SUMMARY, title: null }] }),
      )

      await answer(json(201, {}))

      expect(scrollTo).toHaveBeenCalledExactlyOnceWith(0, 0)
      expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Open' })).toBeInTheDocument()
      expect(openedRoutes()).toHaveLength(0)
    })

    it.each(['Account', 'My routes'])(
      'leaves a traveler who went to "%s" while waiting on that page',
      async (page) => {
        const user = userEvent.setup()
        const answer = await planWithoutAnswer(user)
        fetchMock.mockResolvedValue(json(200, { saved: [], drafts: [] }))
        await user.click(screen.getByRole('button', { name: page }))

        await answer(json(201, DRAFT))

        expect(screen.getByRole('heading', { name: page })).toBeInTheDocument()
        expect(openedRoutes()).toHaveLength(0)
        expect(scrollTo).not.toHaveBeenCalled()
      },
    )

    it("never opens one traveler's new route for another account (NFR-15)", async () => {
      const user = userEvent.setup()
      const answer = await planWithoutAnswer(user)
      otherTab(CANER)

      await answer(json(201, DRAFT))

      expect(tripForm()).toBeVisible()
      expect(openedRoutes()).toHaveLength(0)
    })

    it('closes the open route for another account and keeps it for the same one (NFR-15, UC-02 A3)', async () => {
      const user = userEvent.setup()
      const answer = await planWithoutAnswer(user)
      fetchMock.mockImplementation(async (url) =>
        String(url).startsWith('/api/v1/routes/')
          ? json(200, DRAFT)
          : json(200, { saved: [], drafts: [] }),
      )
      await answer(json(201, DRAFT))
      await screen.findByRole('heading', { name: 'Draft', level: 1 })

      act(() => clearSession()) // as after a 401: the session ended, nobody logged out
      otherTab(ELENA)
      expect(await screen.findByRole('heading', { name: 'Draft', level: 1 })).toBeInTheDocument()
      const opened = openedRoutes().length

      act(() => clearSession())
      otherTab(CANER)
      expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
      expect(openedRoutes()).toHaveLength(opened)
    })

    it('stays on the form when the API refuses the request', async () => {
      const user = userEvent.setup()
      const answer = await planWithoutAnswer(user)

      const detail = 'Rotala could not plan a route right now. Please try again in a few minutes.'
      await answer(json(503, { detail }))

      expect(tripForm()).toBeVisible()
      expect(screen.getByRole('alert')).toHaveTextContent(detail)
      expect(scrollTo).not.toHaveBeenCalled()
    })
  })

  describe('My routes (UI-07)', () => {
    const summary = (title: string) => ({
      id: crypto.randomUUID(),
      title,
      start_date: '2026-12-26',
      day_count: 3,
      updated_at: '2026-11-24T10:00:00Z',
      version: 1,
    })

    it("replaces one traveler's routes with another's after a login in another tab (FR-15, NFR-15)", async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      fetchMock
        .mockResolvedValueOnce(json(200, { saved: [summary("Elena's trip")], drafts: [] }))
        .mockResolvedValueOnce(json(200, { saved: [summary("Caner's trip")], drafts: [] }))
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      expect(await screen.findByRole('listitem', { name: "Elena's trip" })).toBeInTheDocument()

      otherTab(CANER)

      expect(screen.queryByRole('listitem', { name: "Elena's trip" })).not.toBeInTheDocument()
      expect(await screen.findByRole('listitem', { name: "Caner's trip" })).toBeInTheDocument()
      expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get('Authorization')).toBe(
        `Bearer ${CANER}`,
      )
    })

    it('asks for a login when a route is opened without one, then shows the route (UC-04 E2)', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      fetchMock
        .mockResolvedValueOnce(json(200, { saved: [SUMMARY], drafts: [] }))
        .mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      await user.click(await screen.findByRole('button', { name: 'Open' }))

      expect(await screen.findByRole('status')).toHaveTextContent('Your session has ended.')
      expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
      expect(screen.queryByRole('heading', { level: 1, name: STORED.title! })).toBeNull()

      fetchMock.mockImplementation(async () => json(200, STORED))
      await logInAs(user, ELENA)

      expect(
        await screen.findByRole('heading', { level: 1, name: STORED.title! }),
      ).toBeInTheDocument()
    })

    it('asks for a new login when a rename is answered with 401 (FR-14)', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      fetchMock
        .mockResolvedValueOnce(json(200, { saved: [summary("Elena's trip")], drafts: [] }))
        .mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))
      await user.click(screen.getByRole('button', { name: 'My routes' }))
      await user.click(await screen.findByRole('button', { name: 'Route actions' }))
      await user.click(await screen.findByRole('button', { name: 'Rename' }))

      await user.click(screen.getByRole('button', { name: 'Save' }))

      expect(await screen.findByRole('status')).toHaveTextContent('Your session has ended.')
      expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get('Authorization')).toBe(
        `Bearer ${ELENA}`,
      )
      expect(localStorage.length).toBe(0)
    })
  })

  describe('account page (UI-08)', () => {
    const deleteRequests = () =>
      fetchMock.mock.calls.filter(([url]) => url === '/api/v1/account/delete')

    it('shows the address of the login and goes back to the trip form from the header', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)

      await user.click(screen.getByRole('button', { name: 'Account' }))
      expect(screen.getByText('elena@example.com')).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Plan a trip' }))

      expect(screen.getByLabelText('Start date')).toBeVisible()
    })

    it('logs out from the account page (FR-13)', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))

      await user.click(screen.getByRole('button', { name: 'Log out' }))

      expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
      expect(screen.queryByRole('status')).not.toBeInTheDocument()
      expect(localStorage.length).toBe(0)
    })

    it('deletes the account with its own token and says so on the login page (FR-17)', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.type(screen.getByLabelText('Budget (TL)'), '3000')
      await user.click(screen.getByRole('button', { name: 'Account' }))
      fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))

      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Delete my account' }))

      expect(new Headers(deleteRequests()[0][1]?.headers).get('Authorization')).toBe(
        `Bearer ${ELENA}`,
      )
      expect(await screen.findByRole('status')).toHaveTextContent(
        'Your account and all your routes have been deleted.',
      )
      expect(localStorage.length).toBe(0)
      expect(screen.queryByLabelText('Budget (TL)')).not.toBeInTheDocument()
    })

    it('asks for a new login when the session has ended and returns to the account page (UC-02 A3)', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      fetchMock.mockResolvedValueOnce(json(401, { detail: 'Not authenticated' }))
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Delete my account' }))

      expect(await screen.findByRole('status')).toHaveTextContent('Your session has ended.')
      await logInAs(user, ELENA, 'elena@example.com')

      expect(await screen.findByRole('heading', { name: 'Account' })).toBeInTheDocument()
      expect(screen.getByText('elena@example.com')).toBeInTheDocument()
    })

    it('shows the new account and forgets the typed password when another tab logs in', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')

      otherTab(CANER)

      expect(screen.getByText('caner-id@example.com')).toBeInTheDocument()
      expect(screen.getByLabelText('Password')).toHaveValue('')
    })

    it('lets a late deletion answer change nothing for a newer login', async () => {
      saveSession(ELENA, 3600, 'elena@example.com')
      const user = userEvent.setup()
      render(<App />)
      await user.click(screen.getByRole('button', { name: 'Account' }))
      let answer: (response: Response) => void = () => {}
      fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Delete my account' }))

      otherTab(CANER)
      await act(async () => answer(new Response(null, { status: 204 })))

      expect(currentSession()?.userId).toBe('caner-id')
      expect(
        screen.queryByText('Your account and all your routes have been deleted.'),
      ).not.toBeInTheDocument()
      expect(screen.getByRole('heading', { name: 'Account' })).toBeInTheDocument()
      expect(screen.getByText('caner-id@example.com')).toBeInTheDocument()
    })
  })

  it('opens a route from My routes and goes back (UC-07 step 5, UC-04)', async () => {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    fetchMock
      .mockResolvedValueOnce(json(200, { saved: [{ ...SUMMARY }], drafts: [] }))
      .mockResolvedValueOnce(json(200, STORED))
      .mockResolvedValueOnce(json(200, { saved: [{ ...SUMMARY }], drafts: [] }))

    await user.click(screen.getByRole('button', { name: 'My routes' }))
    await user.click(await screen.findByRole('button', { name: 'Open' }))

    expect(scrollTo).toHaveBeenCalledExactlyOnceWith(0, 0)
    expect(
      await screen.findByRole('heading', { name: 'Cultural Istanbul', level: 1 }),
    ).toBeInTheDocument()
    const opened = fetchMock.mock.calls.find(([url]) => url === `/api/v1/routes/${STORED.id}`)
    expect(new Headers(opened?.[1]?.headers).get('Authorization')).toBe(`Bearer ${ELENA}`)
    expect(screen.getByRole('button', { name: 'My routes' })).toHaveAttribute(
      'aria-current',
      'page',
    )

    await user.click(screen.getByRole('button', { name: 'Back to My routes' }))
    expect(await screen.findByRole('heading', { name: 'My routes' })).toBeInTheDocument()
  })
})

describe('several tabs of one browser (NFR-15, #142)', () => {
  const KEY = 'rotala.session'
  const stored = (token: string, userId: string) =>
    JSON.stringify({
      token,
      userId,
      email: `${userId}@example.com`,
      expiresAt: Date.now() + 3_600_000,
    })
  /** A storage event with everything a browser puts in it. */
  const storageEvent = (key: string | null, oldValue: string | null, newValue: string | null) =>
    window.dispatchEvent(
      new StorageEvent('storage', {
        key,
        oldValue,
        newValue,
        storageArea: localStorage,
        url: window.location.href,
      }),
    )

  /** What another tab does to the storage, as this tab's events, in order. */
  function inAnotherTab(action: () => void) {
    const events: [string, string | null, string | null][] = []
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (
      this: Storage,
      key,
      value,
    ) {
      events.push([key, this.getItem(key), value])
      Object.defineProperty(this, key, { value, configurable: true, enumerable: true, writable: true })
    })
    const removeItem = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(function (
      this: Storage,
      key,
    ) {
      if (this.getItem(key) !== null) events.push([key, this.getItem(key), null])
      delete this[key]
    })
    action()
    setItem.mockRestore()
    removeItem.mockRestore()
    act(() => events.forEach((event) => storageEvent(...event)))
    return events.map(([key]) => key)
  }

  async function elenaTypesABudget() {
    saveSession(ELENA, 3600, 'elena@example.com')
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText('Budget (TL)'), '3000')
    return user
  }

  it('drops the form when the traveler logs out in another tab (FR-13)', async () => {
    await elenaTypesABudget()

    inAnotherTab(() => logOutEverywhere())

    expect(screen.getByRole('tab', { name: 'Log in' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Budget (TL)')).toBeNull()
    expect(screen.queryByText(/Your session has ended/)).toBeNull()
    expect(localStorage.length).toBe(0)
  })

  it('keeps the form when the session ends in another tab, for the same traveler (UC-02 A3)', async () => {
    const user = await elenaTypesABudget()

    // Expiry or a 401 there removes the same entry as a log out.
    inAnotherTab(() => endSessionOf(currentSession()!))

    expect(screen.getByRole('status')).toHaveTextContent('Your session has ended.')
    await logInAs(user, ELENA)
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
  })

  it("ignores another account's log out that arrives late", async () => {
    const user = await elenaTypesABudget()
    await user.click(screen.getByRole('button', { name: 'Account' }))

    act(() => void storageEvent('rotala.logout', null, 'caner-id'))

    expect(screen.getByRole('heading', { name: 'Account' })).toBeInTheDocument()
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
  })

  it("never sends one traveler's form with another account's token (#142)", async () => {
    const user = await elenaTypesABudget()
    // Caner logged in elsewhere; this tab has not processed the event yet.
    localStorage.setItem(KEY, stored(CANER, 'caner-id'))

    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(routeRequests()).toHaveLength(0)
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('')
    expect(currentSession()?.userId).toBe('caner-id')
  })

  it("never sends one traveler's password with another account's token (#142)", async () => {
    const user = await elenaTypesABudget()
    await user.click(screen.getByRole('button', { name: 'Account' }))
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    localStorage.setItem(KEY, stored(CANER, 'caner-id'))

    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    expect(fetchMock).not.toHaveBeenCalled()
    expect(screen.getByText('caner-id@example.com')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toHaveValue('')
  })

  it("lets a deletion end only its own account's session, before the event of a new login", async () => {
    const user = await elenaTypesABudget()
    await user.click(screen.getByRole('button', { name: 'Account' }))
    let answer: (response: Response) => void = () => {}
    fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))
    localStorage.setItem(KEY, stored(CANER, 'caner-id'))

    await act(async () => answer(new Response(null, { status: 204 })))

    expect(currentSession()?.userId).toBe('caner-id')
  })

  it('logs out only the account the page shows, not a newer login of another tab (FR-13)', async () => {
    const user = await elenaTypesABudget()
    await user.click(screen.getByRole('button', { name: 'Account' }))
    // Caner logged in elsewhere; this tab has not processed the event yet.
    localStorage.setItem(KEY, stored(CANER, 'caner-id'))
    const broadcast = vi.spyOn(Storage.prototype, 'setItem')

    await user.click(screen.getByRole('button', { name: 'Log out' }))

    expect(currentSession()?.userId).toBe('caner-id')
    expect(broadcast).not.toHaveBeenCalled()
    expect(screen.getByText('caner-id@example.com')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Plan a trip' }))
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('')
  })

  describe('a login answered after another tab logged in', () => {
    async function elenaLogsInSlowly() {
      const user = userEvent.setup()
      render(<App />)
      let answer: (response: Response) => void = () => {}
      fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
      await user.type(screen.getByLabelText('E-mail address'), 'elena@example.com')
      await user.type(screen.getByLabelText('Password'), 'correct horse battery')
      await user.click(screen.getByRole('button', { name: 'Log in' }))
      return () =>
        act(async () =>
          answer(json(200, { access_token: ELENA, token_type: 'bearer', expires_in: 3600 })),
        )
    }

    it('keeps the newer login when its event came first', async () => {
      const answer = await elenaLogsInSlowly()
      otherTab(CANER)

      await answer()

      expect(currentSession()?.userId).toBe('caner-id')
      expect(screen.getByRole('navigation', { name: 'Pages' })).toBeInTheDocument()
    })

    it('keeps the newer login when its event has not come yet', async () => {
      const answer = await elenaLogsInSlowly()
      localStorage.setItem(KEY, stored(CANER, 'caner-id'))

      await answer()

      expect(currentSession()?.userId).toBe('caner-id')
      await userEvent.setup().click(screen.getByRole('button', { name: 'Account' }))
      expect(screen.getByText('caner-id@example.com')).toBeInTheDocument()
    })
  })

  it("keeps another account's form when a late deletion answer arrives (FR-17)", async () => {
    const user = await elenaTypesABudget()
    await user.click(screen.getByRole('button', { name: 'Account' }))
    let answer: (response: Response) => void = () => {}
    fetchMock.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))

    // Caner logs in, fills the form, and that session ends before the answer.
    otherTab(CANER)
    await user.click(screen.getByRole('button', { name: 'Plan a trip' }))
    await user.type(screen.getByLabelText('Budget (TL)'), '9000')
    otherTab(null)
    await act(async () => answer(new Response(null, { status: 204 })))

    expect(screen.queryByText(/Your account and all your routes have been deleted/)).toBeNull()
    await logInAs(user, CANER)
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('9000')
  })
})
