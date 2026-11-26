/** Formatting of the trip summary card (WBS-3.2). */
import { describe, expect, it } from 'vitest'

import { formatLira, parseBudget } from '@/trip/summary'

describe('formatLira', () => {
  it('shows whole amounts without decimals', () => {
    expect(formatLira(3000)).toBe('₺3,000')
  })

  it('keeps the kuruş of the entered budget instead of rounding it', () => {
    expect(formatLira(99_999_999.99)).toBe('₺99,999,999.99')
    expect(formatLira(3000.5)).toBe('₺3,000.50')
  })
})

describe('parseBudget', () => {
  it('reads a decimal comma or point with up to two decimals', () => {
    expect(parseBudget('3000')).toBe(3000)
    expect(parseBudget(' 3000,5 ')).toBe(3000.5)
    expect(parseBudget('3000.50')).toBe(3000.5)
  })

  it('reads nothing from a number with thousands separators', () => {
    expect(parseBudget('15,000')).toBeNull()
    expect(parseBudget('1.500')).toBeNull()
  })
})
