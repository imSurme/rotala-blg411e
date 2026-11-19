/**
 * Trip request form (WBS-3.2). Tests FR-18, FR-20 and FR-21; SC-05 (@FR-20) in
 * tests/acceptance/features/trip_request.feature.
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { TripForm } from '@/trip/TripForm'
import type { SubmitResult, TripRequest } from '@/trip/types'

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
      'For one traveler: entry fees, meals and local transport. Accommodation and shopping are not included.',
    )
  })

  it('sends every entered field (FR-18)', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn<(r: TripRequest) => Promise<SubmitResult>>().mockResolvedValue({ ok: true })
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
      interests: ['museum', 'viewpoint'],
    })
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

  it('shows progress and sends the request only once while it is being generated (FR-21)', async () => {
    const user = userEvent.setup()
    let finish: (result: SubmitResult) => void = () => {}
    const onSubmit = vi
      .fn<(r: TripRequest) => Promise<SubmitResult>>()
      .mockImplementation(() => new Promise((resolve) => (finish = resolve)))
    render(<TripForm onSubmit={onSubmit} />)

    await fillValidForm(user)
    const button = screen.getByRole('button', { name: 'Plan my trip' })
    await user.click(button)
    await user.click(button)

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

    const summary = screen.getByRole('complementary', { name: 'Your trip' })
    expect(summary).toHaveTextContent('Sun 20 Dec – Mon 21 Dec')
    expect(summary).toHaveTextContent('₺3,000')
    expect(summary).toHaveTextContent('About ₺1,500 a day')
  })
})
