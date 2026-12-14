/** UI-03. The selected detent depends on position and recent velocity. */
import { expect, it } from 'vitest'
import { snapSheet } from '@/routes/useSheet'
const heights = { list: 0, both: 320, map: 510 }
it('settles near the release point after a slow pull', () => {
  expect(snapSheet(280, 0, heights)).toBe('both')
  expect(snapSheet(420, 0, heights)).toBe('map')
})
it('carries a flick beyond the nearest stop and bounds overscroll', () => {
  expect(snapSheet(275, -1.1, heights)).toBe('list')
  expect(snapSheet(360, 0.8, heights)).toBe('map')
  expect(snapSheet(-20, -2, heights)).toBe('list')
})
