/**
 * Trip request form (WBS-3.2). Tests FR-18, FR-20 and FR-21; SC-05 (@FR-20) in
 * tests/acceptance/features/trip_request.feature.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { chooseLanguage } from '@/i18n'
import { DAILY_ESTIMATE_TRY } from '@/trip/budget'
import { TripForm } from '@/trip/TripForm'
import {
  BUDGET_LEVELS,
  type Accommodation,
  type SubmitResult,
  type TripRequest,
} from '@/trip/types'

/** The map is tested in StayPicker.test.tsx; here it only gives a point back. */
vi.mock('@/trip/StayPicker', () => ({
  default: ({ value, choose }: { value?: Accommodation; choose: (a: Accommodation) => void }) => (
    <>
      <button type="button" onClick={() => choose({ lat: 41, lon: 29, ...value })}>
        Same point
      </button>
      <button type="button" onClick={() => choose({ lon: 29, ...value, lat: 41.05 })}>
        Other latitude
      </button>
      <button type="button" onClick={() => choose({ lat: 41, ...value, lon: 29.05 })}>
        Other longitude
      </button>
    </>
  ),
}))

async function fillValidForm(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText('Start date'), '2026-12-20')
  await user.type(screen.getByLabelText('Number of days'), '2')
  await user.type(screen.getByLabelText('Budget (TL)'), '3000')
  await user.click(screen.getByLabelText('Mid-range'))
  await user.click(screen.getByLabelText('Relaxed'))
  await user.click(screen.getByLabelText('Turkish citizen'))
  await user.click(screen.getByLabelText('Museums'))
  await user.click(screen.getByLabelText('Viewpoints'))
}

describe('TripForm', () => {
  it('shows every trip request field with foreign visitor as the default (FR-18)', () => {
    render(<TripForm onSubmit={vi.fn()} />)

    for (const label of ['Start date', 'Number of days', 'Budget (TL)']) {
      expect(screen.getByLabelText(label)).toBeInTheDocument()
    }
    for (const group of ['Budget level', 'Pace', 'Visitor type', 'Interests']) {
      expect(screen.getByRole('group', { name: group })).toBeInTheDocument()
    }
    for (const option of ['Economy', 'Mid-range', 'High', 'Relaxed', 'Normal', 'Intensive']) {
      expect(screen.getByLabelText(option)).not.toBeChecked()
    }
    expect(screen.getByLabelText('Foreign visitor')).toBeChecked()
    expect(screen.getByLabelText('Turkish citizen')).not.toBeChecked()
    for (const interest of [
      'Museums',
      'Palaces',
      'Historic sites',
      'Places of worship',
      'Viewpoints',
      'Parks',
      'Markets',
      'Other attractions',
    ]) {
      expect(screen.getByLabelText(interest)).not.toBeChecked()
    }
  })

  it('says what the budget covers (FR-18, BR-05)', () => {
    render(<TripForm onSubmit={vi.fn()} />)

    expect(screen.getByLabelText('Budget (TL)')).toHaveAccessibleDescription(
      'Your total covers entry fees, meals and local transport for one traveler. It excludes accommodation and shopping.',
    )
  })

  it('sends every entered field (FR-18)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: true })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(onSubmit).toHaveBeenCalledExactlyOnceWith({
      start_date: '2026-12-20',
      day_count: 2,
      budget_try: '3000',
      budget_level: 'mid_range',
      pace: 'relaxed',
      visitor_type: 'citizen',
      transport_mode: 'driving',
      interests: ['museum', 'viewpoint'],
    })
  })

  it('sends the transport mode it shows as chosen when the traveler does not touch it (CR-16)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: true })
    render(<TripForm onSubmit={onSubmit} />)

    expect(screen.getByLabelText('Car or taxi')).toBeChecked()
    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(onSubmit).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ transport_mode: 'driving' }),
    )
  })

  it('keeps the entered values and names the invalid field after a rejection (FR-20, SC-05)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({
      ok: false,
      fieldErrors: { interests: 'Choose at least one interest' },
    })
    render(<TripForm onSubmit={onSubmit} />)

    await user.type(screen.getByLabelText('Budget (TL)'), '3000')
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByText('Choose at least one interest')).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Interests' })).toHaveAccessibleDescription(
      'Choose at least one interest',
    )
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')
  })

  it('shows a plain message when the request fails for another reason and keeps the values', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({
      ok: false,
      fieldErrors: {},
      message: 'Rotala could not be reached. Check your connection and try again.',
    })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Rotala could not be reached. Check your connection and try again.',
    )
    expect(screen.getByLabelText('Number of days')).toHaveValue(2)
    expect(screen.getByLabelText('Museums')).toBeChecked()
  })

  it('shows a plain message and lets the traveler try again when sending fails', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockRejectedValueOnce(new Error('unexpected'))
      .mockResolvedValueOnce({ ok: true })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    const button = screen.getByRole('button', { name: 'Plan my trip' })
    await user.click(button)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
    expect(button).toBeEnabled()
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('3000')

    await user.click(button)
    expect(onSubmit).toHaveBeenCalledTimes(2)
  })

  it('shows the message of a field without a control above the button (FR-19)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({
      ok: false,
      fieldErrors: { accommodation: 'The accommodation must be in Istanbul' },
    })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The accommodation must be in Istanbul',
    )
  })

  it('shows the message of a field the form has no control for above the button (FR-19)', async () => {
    const user = userEvent.setup()
    render(
      <TripForm
        onSubmit={vi.fn().mockResolvedValue({
          ok: false,
          fieldErrors: { trip: 'This trip cannot be planned' },
        })}
      />,
    )

    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    const message = await screen.findByRole('alert')
    expect(message).toHaveTextContent('This trip cannot be planned')
    expect(message).toHaveClass('form-error')
  })

  it('shows a plain message when a refusal names nothing it can show', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: false, fieldErrors: {} })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
  })

  it('removes the old field messages when a later submit fails (FR-20)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValueOnce({
        ok: false,
        fieldErrors: { budget_try: 'Enter a budget greater than 0 TL' },
      })
      .mockRejectedValueOnce(new Error('unexpected'))
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    const button = screen.getByRole('button', { name: 'Plan my trip' })
    await user.click(button)
    expect(await screen.findByText('Enter a budget greater than 0 TL')).toBeInTheDocument()

    await user.click(button)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong. Please try again.',
    )
    expect(screen.queryByText('Enter a budget greater than 0 TL')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Budget (TL)')).not.toHaveAttribute('aria-invalid', 'true')
  })

  it.each(['15,000', '15.000', '1,500.50', '15 000', '3000.505', 'abc'])(
    'refuses the budget %s before sending, so it is never read as a smaller amount (FR-18)',
    async (typed) => {
      const user = userEvent.setup()
      const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>()
      render(<TripForm onSubmit={onSubmit} />)

      await fillValidForm(user)
      await user.clear(screen.getByLabelText('Budget (TL)'))
      await user.type(screen.getByLabelText('Budget (TL)'), typed)
      await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

      expect(onSubmit).not.toHaveBeenCalled()
      expect(
        screen.getByText('Enter the budget without thousands separators, e.g. 15000 or 15000.50'),
      ).toBeInTheDocument()
      expect(screen.getByLabelText('Budget (TL)')).toHaveValue(typed)
      expect(screen.getByLabelText('Budget (TL)')).toHaveFocus()
      expect(screen.getByRole('complementary', { name: 'Your trip' })).not.toHaveTextContent('₺15')
    },
  )

  it.each(['15000', '15000,5', '15000.50', '-5', '0'])(
    'sends the budget %s, which the API checks (FR-19)',
    async (typed) => {
      const user = userEvent.setup()
      const onSubmit = vi
        .fn<(r: TripRequest) => Promise<SubmitResult>>()
        .mockResolvedValue({ ok: true })
      render(<TripForm onSubmit={onSubmit} />)

      await fillValidForm(user)
      await user.clear(screen.getByLabelText('Budget (TL)'))
      await user.type(screen.getByLabelText('Budget (TL)'), typed)
      await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

      expect(onSubmit).toHaveBeenCalledOnce()
    },
  )

  it('shows progress and sends the request only once while it is being generated (FR-21)', async () => {
    const user = userEvent.setup()
    let finish: (result: SubmitResult) => void = () => {}
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockImplementation(() => new Promise((resolve) => (finish = resolve)))
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    const button = screen.getByRole('button', { name: 'Plan my trip' })
    // Two submits in the same tick, before React disables the button.
    const form = button.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    await vi.waitFor(() => expect(button).toBeDisabled())

    expect(screen.getByRole('status')).toHaveTextContent('Planning your route')
    expect(button).toBeDisabled()
    expect(onSubmit).toHaveBeenCalledTimes(1)

    finish({ ok: true })
    await vi.waitFor(() => expect(button).toBeEnabled())
    expect(screen.queryByRole('status')).toHaveTextContent('')
  })

  it('changes the number of days with the stepper, within 1 to 7 (FR-18)', async () => {
    const user = userEvent.setup()
    render(<TripForm onSubmit={vi.fn()} />)
    const days = screen.getByLabelText('Number of days')

    await user.click(screen.getByRole('button', { name: 'Fewer days' }))
    expect(days).toHaveValue(1)
    for (let i = 0; i < 8; i++) await user.click(screen.getByRole('button', { name: 'More days' }))
    expect(days).toHaveValue(7)
    expect(screen.getByRole('button', { name: 'More days' })).toBeDisabled()
  })

  it('summarizes the entered trip next to the button', async () => {
    const user = userEvent.setup()
    render(<TripForm onSubmit={vi.fn()} />)

    await fillValidForm(user)
    await user.type(screen.getByLabelText('Budget (TL)'), '{Backspace}1')

    const summary = screen.getByRole('complementary', { name: 'Your trip' })
    expect(summary).toHaveTextContent('Sun 20 Dec – Mon 21 Dec')
    expect(summary).toHaveTextContent('₺3,001')
    expect(summary).toHaveTextContent('About ₺1,501 a day')
  })
})

describe('the start date (FR-19, #179)', () => {
  afterEach(() => void vi.useRealTimers())

  const at = (now: string) => vi.useFakeTimers({ toFake: ['Date'], now: new Date(now) })
  const startDate = () => screen.getByLabelText('Start date')

  it('offers today in Istanbul as the first date, also when it is still yesterday elsewhere', () => {
    at('2026-12-19T21:30:00Z') // 00:30 on 20 December in Istanbul
    render(<TripForm onSubmit={vi.fn()} />)

    expect(startDate()).toHaveAttribute('min', '2026-12-20')
  })

  it('moves on when the page stays open past midnight', () => {
    at('2026-12-19T20:59:00Z')
    render(<TripForm onSubmit={vi.fn()} />)
    expect(startDate()).toHaveAttribute('min', '2026-12-19')

    vi.setSystemTime(new Date('2026-12-19T21:01:00Z'))
    fireEvent.focus(startDate())

    expect(startDate()).toHaveAttribute('min', '2026-12-20')
  })

  it('moves on at midnight while the field keeps the focus (#200 review)', () => {
    vi.useFakeTimers({
      toFake: ['Date', 'setTimeout', 'clearTimeout'],
      now: new Date('2026-12-19T20:59:00Z'),
    })
    render(<TripForm onSubmit={vi.fn()} />)
    fireEvent.focus(startDate())

    act(() => void vi.advanceTimersByTime(2 * 60_000))

    expect(startDate()).toHaveAttribute('min', '2026-12-20')
    act(() => void vi.advanceTimersByTime(24 * 3_600_000))
    expect(startDate()).toHaveAttribute('min', '2026-12-21')
  })

  it('keeps a typed past date and shows the message of the API next to it', async () => {
    const message = 'The start date cannot be in the past'
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: false, fieldErrors: { start_date: message } })
    const user = userEvent.setup()
    render(<TripForm onSubmit={onSubmit} />)

    await user.type(startDate(), '1993-05-01')
    await user.click(screen.getByRole('button', { name: /plan/i }))

    expect(await screen.findByText(message)).toBeVisible()
    expect(startDate()).toHaveAccessibleDescription(message)
    expect(startDate()).toHaveValue('1993-05-01')
  })

  it('sends transport_mode when the traveler chooses public transport (CR-16)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: true })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    await user.click(screen.getByLabelText('Public transport'))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        transport_mode: 'transit',
      }),
    )
  })
})

describe('the hint for a budget below the estimates (#240, BR-11)', () => {
  afterEach(() => act(() => chooseLanguage('en')))

  const budget = () => screen.getByLabelText('Budget (TL)')
  const days = () => screen.getByLabelText('Number of days')
  const hint = () => screen.queryByText(/^Meals and transport need about/)

  /** The form with the three fields the hint needs; '' leaves a field empty. */
  function fill(dayCount: string, amount: string, level?: string) {
    render(<TripForm onSubmit={vi.fn()} />)
    fireEvent.change(days(), { target: { value: dayCount } })
    fireEvent.change(budget(), { target: { value: amount } })
    if (level) fireEvent.click(screen.getByLabelText(level))
  }

  it.each([
    ['3', '5000', 'Mid-range', '₺7,500'],
    ['1', '2499.99', 'Mid-range', '₺2,500'],
    ['7', '40599', 'High', '₺40,600'],
  ])('%s days, %s TL, %s: names %s', (dayCount, amount, level, needed) => {
    fill(dayCount, amount, level)

    expect(hint()).toHaveTextContent(
      `Meals and transport need about ${needed}, without entry fees. Raise your budget or choose a lower budget level.`,
    )
    expect(budget()).toHaveAccessibleDescription(
      expect.stringContaining(`Meals and transport need about ${needed}`),
    )
    expect(budget()).not.toHaveAttribute('aria-invalid', 'true')
  })

  it('does not suggest a lower level than economy', () => {
    fill('2', '2099', 'Economy')

    expect(hint()).toHaveTextContent(
      /^Meals and transport need about ₺2,100, without entry fees\. Raise your budget\.$/,
    )
  })

  it.each([
    ['1000', 'High', false],
    ['3149.99', 'High', false],
    ['3150', 'High', true],
    ['3149.99', 'Mid-range', false],
    ['3150', 'Mid-range', true],
  ])(
    '3 days, %s TL, %s: suggests a lower level only if economy fits (%s)',
    (amount, level, fits) => {
      fill('3', amount, level)

      expect(hint()).toHaveTextContent(
        fits ? /Raise your budget or choose a lower budget level\.$/ : /Raise your budget\.$/,
      )
    },
  )

  it('appears in a polite live region that is always on the page (NFR-20)', () => {
    fill('3', '5000')
    const region = document.querySelector('#budget-note [aria-live]')
    expect(region).toHaveAttribute('aria-live', 'polite')
    expect(region).not.toHaveAttribute('role')
    expect(region).toBeEmptyDOMElement()

    fireEvent.click(screen.getByLabelText('Mid-range'))
    expect(region).toContainElement(hint())

    fireEvent.click(screen.getByLabelText('Economy'))
    expect(region).toBeInTheDocument()
    expect(region).toBeEmptyDOMElement()
  })

  it('is in Turkish too', () => {
    fill('3', '5000', 'Mid-range')
    act(() => chooseLanguage('tr'))
    const need = 'Yemek ve ulaşım için yaklaşık ₺7.500 gerekir, giriş ücretleri hariç.'

    expect(
      screen.getByText(`${need} Bütçeni artır veya daha düşük bir bütçe düzeyi seç.`),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Ekonomik'))
    expect(screen.queryByText(/^Yemek ve ulaşım için/)).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Bütçe (TL)'), { target: { value: '3000' } })
    expect(
      screen.getByText(
        'Yemek ve ulaşım için yaklaşık ₺3.150 gerekir, giriş ücretleri hariç. Bütçeni artır.',
      ),
    ).toBeInTheDocument()
  })

  it.each([
    ['the estimates exactly', '3', '7500', 'Mid-range'],
    ['more than the estimates', '3', '7500,01', 'Mid-range'],
    ['no days', '', '100', 'Mid-range'],
    ['too many days', '8', '100', 'Mid-range'],
    ['half a day', '1.5', '100', 'Mid-range'],
    ['no budget', '3', '', 'Mid-range'],
    ['a budget of 0', '3', '0', 'Mid-range'],
    ['a budget in the wrong format', '3', '5,000', 'Mid-range'],
    ['no budget level', '3', '100', undefined],
  ])('is not shown for %s', (_, dayCount, amount, level) => {
    fill(dayCount, amount, level)

    expect(hint()).not.toBeInTheDocument()
  })

  it('follows the days, the budget and the level', async () => {
    const user = userEvent.setup()
    fill('2', '5000', 'Mid-range')
    expect(hint()).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'More days' }))
    expect(hint()).toHaveTextContent('₺7,500')
    await user.click(screen.getByLabelText('High'))
    expect(hint()).toHaveTextContent('₺17,400')
    await user.click(screen.getByLabelText('Economy'))
    expect(hint()).not.toBeInTheDocument()
    await user.clear(budget())
    await user.type(budget(), '3000')
    expect(hint()).toHaveTextContent('₺3,150')
  })

  it('never blocks the planning', async () => {
    const user = userEvent.setup()
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockResolvedValue({ ok: true })
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    expect(hint()).toHaveTextContent('₺5,000')
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    expect(onSubmit).toHaveBeenCalledOnce()
  })

  it('uses the default amounts of the backend settings', () => {
    const config = readFileSync(resolve(process.cwd(), '../backend/app/core/config.py'), 'utf8')
    const setting = (name: string) =>
      Number(new RegExp(`${name}: Money = Decimal\\("([\\d.]+)"\\)`).exec(config)?.[1])

    for (const level of BUDGET_LEVELS)
      expect(DAILY_ESTIMATE_TRY[level]).toBe(
        setting(`lunch_try_${level}`) +
          setting(`dinner_try_${level}`) +
          setting(`transport_try_${level}`),
      )
  })
})

describe('an error after its field changes (#240, FR-20)', () => {
  const FIELDS = ['start_date', 'day_count', 'budget_try', 'budget_level', 'pace', 'interests']

  /** The form after a refusal that names every field, each with its own message. */
  async function refused() {
    const user = userEvent.setup()
    render(
      <TripForm
        onSubmit={vi.fn().mockResolvedValue({
          ok: false,
          fieldErrors: Object.fromEntries(FIELDS.map((field) => [field, `Error of ${field}`])),
        })}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await screen.findByText('Error of start_date')
    return user
  }
  const shown = () => FIELDS.filter((field) => screen.queryByText(`Error of ${field}`))

  it.each<[string, (user: ReturnType<typeof userEvent.setup>) => Promise<void>]>([
    [
      'start_date',
      async () =>
        void fireEvent.change(screen.getByLabelText('Start date'), {
          target: { value: '2026-12-26' },
        }),
    ],
    ['day_count', (user) => user.type(screen.getByLabelText('Number of days'), '3')],
    ['day_count', (user) => user.click(screen.getByRole('button', { name: 'More days' }))],
    ['budget_try', (user) => user.type(screen.getByLabelText('Budget (TL)'), '9')],
    ['budget_level', (user) => user.click(screen.getByLabelText('Economy'))],
    ['pace', (user) => user.click(screen.getByLabelText('Relaxed'))],
    ['interests', (user) => user.click(screen.getByLabelText('Museums'))],
  ])('is removed for %s, the other errors stay', async (field, change) => {
    const user = await refused()
    expect(shown()).toEqual(FIELDS)

    await change(user)

    expect(shown()).toEqual(FIELDS.filter((other) => other !== field))
  })

  it('leaves the focus in the field while the traveler types', async () => {
    const user = await refused()
    expect(screen.getByLabelText('Start date')).toHaveFocus()

    await user.type(screen.getByLabelText('Budget (TL)'), '9000')

    expect(screen.getByLabelText('Budget (TL)')).toHaveFocus()
    expect(screen.getByLabelText('Budget (TL)')).toHaveValue('9000')
  })
})

describe('a refusal of empty fields (FR-20, NFR-18)', () => {
  const REQUIRED = {
    start_date: 'Field required',
    day_count: 'Field required',
    budget_try: 'Field required',
    budget_level: 'Field required',
    pace: 'Field required',
  }
  const FIELDS = [
    ['start_date', 'Choose a start date', 'Başlangıç tarihi seç'],
    ['day_count', 'Choose the number of days', 'Gün sayısını seç'],
    ['budget_try', 'Enter your total budget', 'Toplam bütçeni gir'],
    ['budget_level', 'Choose a budget level', 'Bir bütçe düzeyi seç'],
    ['pace', 'Choose a pace', 'Bir tempo seç'],
  ] as const

  afterEach(() => act(() => chooseLanguage('en')))

  it('says at each field what to do, in both languages', async () => {
    const user = userEvent.setup()
    render(
      <TripForm onSubmit={vi.fn().mockResolvedValue({ ok: false, fieldErrors: REQUIRED })} />,
    )
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    for (const [field, english] of FIELDS)
      expect(document.getElementById(`${field}-error`)).toHaveTextContent(english)
    act(() => chooseLanguage('tr'))
    for (const [field, , turkish] of FIELDS)
      expect(document.getElementById(`${field}-error`)).toHaveTextContent(turkish)
    expect(screen.queryByText(/Field required|Bu alan zorunlu/)).not.toBeInTheDocument()
  })

  it('puts the message of the budget right after the field, before the notes', async () => {
    const user = userEvent.setup()
    render(
      <TripForm onSubmit={vi.fn().mockResolvedValue({ ok: false, fieldErrors: REQUIRED })} />,
    )
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))

    const budget = screen.getByLabelText('Budget (TL)')
    expect(budget.closest('.money')?.nextElementSibling).toHaveAttribute('id', 'budget_try-error')
    expect(budget).toHaveAccessibleDescription(/Enter your total budget/)
  })
})

describe('help with the budget and the stay (FR-18, NFR-17)', () => {
  it('shows what meals and transport cost a day at the chosen level', async () => {
    const user = userEvent.setup()
    render(<TripForm onSubmit={vi.fn()} />)
    const section = document.querySelector('[data-section="Budget"]')!

    expect(section).toHaveTextContent('Your spending style sets meal and transport estimates.')
    await user.click(screen.getByLabelText('Mid-range'))
    expect(section).toHaveTextContent('About ₺2,500 a day for meals and transport at this level.')
    // The same element as before the choice, so a screen reader hears the change.
    expect(screen.getByText(/^About ₺2,500 a day/)).toHaveAttribute('aria-live', 'polite')
    await user.click(screen.getByLabelText('Economy'))
    expect(section).toHaveTextContent('About ₺1,050 a day')
  })

  it('gives an example budget that covers a short trip, marked as an example', () => {
    render(<TripForm onSubmit={vi.fn()} />)

    const example = screen.getByLabelText('Budget (TL)').getAttribute('placeholder')!
    expect(example).toMatch(/^e\.g\. \d+$/)
    expect(Number(example.match(/\d+/)![0])).toBeGreaterThanOrEqual(
      3 * DAILY_ESTIMATE_TRY.mid_range,
    )
  })

  it('has a heading for the accommodation like for the other parts of the form', () => {
    render(<TripForm onSubmit={vi.fn()} />)

    const heading = screen.getByRole('heading', { level: 2, name: 'Accommodation' })
    const section = heading.closest('section')
    expect(section).toContainElement(screen.getByRole('button', { name: 'Choose on map' }))
    expect(section).toHaveTextContent('Optional')
  })
})

describe('an error about the accommodation (#240, FR-20)', () => {
  const error = () => screen.queryByText('The accommodation must be in Istanbul')

  /** The form after a refusal of the chosen point. */
  async function refused() {
    const user = userEvent.setup()
    render(
      <TripForm
        onSubmit={vi.fn().mockResolvedValue({
          ok: false,
          fieldErrors: { accommodation: 'The accommodation must be in Istanbul' },
        })}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Choose on map' }))
    await user.click(await screen.findByRole('button', { name: 'Same point' }))
    await user.click(screen.getByRole('button', { name: 'Plan my trip' }))
    await screen.findByText('The accommodation must be in Istanbul')
    return user
  }

  it('stays when only the name changes', async () => {
    const user = await refused()

    await user.type(screen.getByLabelText('Accommodation name'), 'Hotel')

    expect(screen.getByLabelText('Accommodation name')).toHaveValue('Hotel')
    expect(error()).toBeInTheDocument()
  })

  it('stays when the same point is chosen again', async () => {
    const user = await refused()

    await user.click(screen.getByRole('button', { name: 'Change stay' }))
    await user.click(await screen.findByRole('button', { name: 'Same point' }))

    expect(error()).toBeInTheDocument()
  })

  it.each(['Other latitude', 'Other longitude'])('is removed for another point: %s', async (to) => {
    const user = await refused()

    await user.click(screen.getByRole('button', { name: 'Change stay' }))
    await user.click(await screen.findByRole('button', { name: to }))

    expect(error()).not.toBeInTheDocument()
  })

  it('is removed with the accommodation', async () => {
    const user = await refused()

    await user.click(screen.getByRole('button', { name: 'Remove accommodation' }))

    expect(error()).not.toBeInTheDocument()
  })
})
