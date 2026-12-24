/** The accommodation map of the trip form. Tests FR-18, NFR-20 and NFR-29. */
import { act, render, screen } from '@testing-library/react'
import L from 'leaflet'
import { afterEach, expect, it, vi } from 'vitest'

import StayPicker from '@/trip/StayPicker'

afterEach(() => vi.restoreAllMocks())

const STAY = { lat: 41.01, lon: 28.97 }

it('keeps its map while the name of the stay is typed, and moves for another point', () => {
  const maps = vi.spyOn(L, 'map')
  const { rerender } = render(<StayPicker value={STAY} choose={vi.fn()} />)
  rerender(<StayPicker value={{ ...STAY, name: 'H' }} choose={vi.fn()} />)
  rerender(<StayPicker value={{ ...STAY, name: 'Hotel' }} choose={vi.fn()} />)
  expect(maps).toHaveBeenCalledOnce()

  rerender(<StayPicker value={{ ...STAY, lat: 41.02 }} choose={vi.fn()} />)
  expect(maps).toHaveBeenCalledTimes(2)
})

it.each([
  ['map', () => vi.spyOn(L, 'map')],
  ['tile layer', () => vi.spyOn(L, 'tileLayer')],
])('says that the map is unavailable when its %s cannot be set up', (_, spy) => {
  spy().mockImplementation(() => {
    throw new Error('setup failed')
  })
  const { unmount } = render(<StayPicker choose={vi.fn()} />)

  expect(screen.getByRole('alert')).toHaveTextContent('Map unavailable')
  expect(screen.getByRole('button', { name: 'Use map center' })).toBeDisabled()
  expect(() => unmount()).not.toThrow()
})

it('stays on the page when Leaflet fails to remove the map', () => {
  const remove = L.Map.prototype.remove
  vi.spyOn(L.Map.prototype, 'remove').mockImplementation(function (this: L.Map) {
    remove.call(this) // so this test leaves no map behind
    throw new TypeError('half built')
  })
  const { unmount } = render(<StayPicker choose={vi.fn()} />)
  expect(() => unmount()).not.toThrow()
})

it('keeps a partly loaded map usable when later tiles fail', () => {
  const tiles = vi.spyOn(L, 'tileLayer')
  render(<StayPicker choose={vi.fn()} />)
  const layer = tiles.mock.results[0].value
  act(() => void layer.fire('tileerror'))
  expect(screen.getByRole('alert')).toBeVisible()
  act(() => {
    layer.fire('tileload')
    layer.fire('tileerror')
  })
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByRole('button', { name: 'Use map center' })).toBeEnabled()
})

it('zooms no further out than the region and no closer than a building', () => {
  const maps = vi.spyOn(L, 'map')
  render(<StayPicker value={STAY} choose={vi.fn()} />)
  const map = maps.mock.results[0].value as L.Map
  act(() => void map.setZoom(0, { animate: false }))
  expect(map.getZoom()).toBe(8)
  act(() => void map.setZoom(40, { animate: false }))
  expect(map.getZoom()).toBe(19)
})

it('zooms with the mouse wheel only while the map has the focus, so the form scrolls past it', () => {
  const maps = vi.spyOn(L, 'map')
  render(<StayPicker value={STAY} choose={vi.fn()} />)
  const map = maps.mock.results[0].value as L.Map

  // Around the pin, not around the pointer: the middle of the map is the chosen point.
  expect(map.options.scrollWheelZoom).toBe('center')
  expect(map.scrollWheelZoom.enabled()).toBe(false)
  act(() => map.getContainer().focus())
  expect(map.scrollWheelZoom.enabled()).toBe(true)
  act(() => map.getContainer().blur())
  expect(map.scrollWheelZoom.enabled()).toBe(false)
})
