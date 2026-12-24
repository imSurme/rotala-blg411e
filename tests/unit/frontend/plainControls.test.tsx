/**
 * The way back to native controls (the PO's condition for Liquid Glass in #168): the build setting
 * VITE_CONTROLS=plain swaps the controls behind `components/ui/glass` and `Action`, and the pages
 * stay as they are. Tests FR-18, FR-21 and NFR-20.
 */
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { STORED } from './storedRoute'

// Public transport suggestions (FR-69) are tested in transit.test.tsx; here they never answer, so
// the page asks the API for nothing else than these tests expect.
vi.mock('@/api/transit', () => ({ getTransit: () => new Promise(() => {}) }))
vi.mock('@/api/paths', () => ({ getPaths: () => new Promise(() => {}) })) // tested in streetPaths.test.tsx

beforeEach(() => {
  vi.resetModules()
  vi.stubEnv('VITE_CONTROLS', 'plain')
  // Present in every browser; without it `Action` is native anyway and this would prove nothing.
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.resetModules()
})

it('plans a trip with native radios and a native button', async () => {
  const { TripForm } = await import('@/trip/TripForm')
  const user = userEvent.setup()
  const onSubmit = vi.fn().mockReturnValue(new Promise(() => {})) // still planning
  const { container } = render(<TripForm onSubmit={onSubmit} />)

  const level = screen.getByRole('radio', { name: 'Mid-range' })
  expect(level.tagName).toBe('INPUT')
  await user.click(level)
  expect(level).toBeChecked()
  const pace = within(screen.getByRole('group', { name: 'Pace' }))
  await user.click(pace.getByRole('radio', { name: 'Relaxed' }))
  await user.keyboard('{ArrowDown}')
  expect(pace.getByRole('radio', { name: 'Normal' })).toBeChecked()
  const plan = screen.getByRole('button', { name: 'Plan my trip' })
  await user.dblClick(plan)

  expect(onSubmit).toHaveBeenCalledOnce()
  expect(onSubmit.mock.calls[0][0]).toMatchObject({ budget_level: 'mid_range', pace: 'normal' })
  expect(container.querySelector('canvas, .glass-submit')).toBeNull()
}, 15_000)

it('shows the route view with the same buttons and no canvas', async () => {
  const { RouteView } = await import('@/routes/RouteView')
  const { container } = render(
    <RouteView load={async () => ({ ok: true, route: STORED })} save={vi.fn()} onBack={vi.fn()} />,
  )

  expect(await screen.findByRole('tab', { name: /Day 1/ })).toHaveAttribute('aria-selected', 'true')
  for (const name of ['Fit route', 'Zoom in', 'Zoom out'])
    expect(screen.getByRole('button', { name })).toBeEnabled()
  expect(screen.getByRole('textbox', { name: 'Describe a change' })).toBeEnabled()
  expect(container.querySelector('canvas')).toBeNull()
}, 15_000)

it.each(['', '  ', 'glass'])('keeps Liquid Glass for the setting "%s"', async (value) => {
  vi.stubEnv('VITE_CONTROLS', value)
  const { PLAIN_CONTROLS } = await import('@/components/ui/controls')
  expect(PLAIN_CONTROLS).toBe(false)
})
