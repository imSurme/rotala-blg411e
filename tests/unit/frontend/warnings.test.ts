/**
 * Warning codes as plain-language text (WBS-8.1). Tests FR-58 and FR-42; route_view.feature
 * (@SC-01, "Warnings are shown as text") and the texts of validation.feature.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import { WARNING_TEXTS, warningText } from '@/routes/warnings'

const backendCodes = () => {
  // Vitest runs in frontend/ (npm test), next to backend/.
  const path = resolve(process.cwd(), '../backend/app/route_engine/warning_codes.py')
  return [...readFileSync(path, 'utf8').matchAll(/^([A-Z][A-Z0-9_]+) = "\1"$/gm)].map((m) => m[1])
}

describe('warningText', () => {
  it('has its own text for every code of the validation layer, never the code itself (FR-58)', () => {
    const codes = backendCodes()
    expect(codes.length).toBeGreaterThanOrEqual(16)
    for (const code of codes) {
      expect(WARNING_TEXTS, `no text for ${code}`).toHaveProperty(code)
      const text = warningText({ code })
      expect(text, code).not.toMatch(/[A-Z]{2,}_[A-Z]/)
      expect(text.length, code).toBeGreaterThan(10)
    }
  })

  it('uses the texts of the scenarios', () => {
    expect(warningText({ code: 'HOURS_UNVERIFIED' })).toBe('Check the opening hours before you go')
    expect(warningText({ code: 'PRAYER_TIMES' })).toBe(
      'Visits may be restricted during prayer times',
    )
    expect(warningText({ code: 'BUDGET_BELOW_ESTIMATES' })).toBe(
      'Your budget does not cover the meal and transport estimates',
    )
    expect(warningText({ code: 'EXPLANATIONS_UNAVAILABLE' })).toBe(
      'Explanations are not available for this route',
    )
    expect(warningText({ code: 'PLACE_INACTIVE' })).toBe('This place is currently not available')
  })

  it('names the place of a visit that is closed at its planned time (FR-34, FR-58)', () => {
    expect(warningText({ code: 'PLACE_CLOSED' }, { placeName: 'Museum C' })).toBe(
      'Museum C is closed at the planned time',
    )
    expect(warningText({ code: 'PLACE_CLOSED' })).toBe('This place is closed at the planned time')
  })

  it('shows a plain text for a code it does not know yet, never the code', () => {
    expect(warningText({ code: 'SOMETHING_NEW' })).toBe('Check this before you go')
  })
})
