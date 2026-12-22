import { en } from '@/i18n/en'

import type { BudgetLevel } from './types'

/**
 * The budget as typed: whole lira with an optional decimal comma or point and up to two decimals
 * ("15000", "15000,5", "15000.50"). A minus sign is let through so the API gives its SC-05
 * message for an amount of 0 or less (FR-19). Anything else, such as "15,000" or "1.500", is
 * refused, because it could be read as a thousands separator or as decimals (review of #63).
 */
const BUDGET_FORMAT = /^-?\d+([.,]\d{1,2})?$/

export const BUDGET_FORMAT_MESSAGE = en.messages.budgetFormat

/** Lunch, dinner and transport of one day in lira: the backend's default settings (BR-11). */
export const DAILY_ESTIMATE_TRY: Record<BudgetLevel, number> = {
  economy: 350 + 500 + 200,
  mid_range: 800 + 1200 + 500,
  high: 1800 + 3000 + 1000,
}

/** The budget as the API reads it ("15000.50"), or null when it is not in the format above. */
export function normalizeBudget(value: string): string | null {
  const trimmed = value.trim()
  return BUDGET_FORMAT.test(trimmed) ? trimmed.replace(',', '.') : null
}
