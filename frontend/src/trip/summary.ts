/** Formatting for the trip summary card. */
import { normalizeBudget } from './budget'

const dayFormat = new Intl.DateTimeFormat('en-GB', {
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})

function parseDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match) return null
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return Number.isNaN(date.getTime()) ? null : date
}

/** Milliseconds until the next midnight in Istanbul, which is UTC+3 all year (FR-19). */
export function untilIstanbulMidnight(now = Date.now()): number {
  const day = 86_400_000
  return day - ((now + 3 * 3_600_000) % day)
}

/** Today in Istanbul as "2026-12-20", whatever the device's time zone (FR-19). */
export function todayInIstanbul(): string {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'Europe/Istanbul' })
}

/** The date of day `dayNumber` of a trip starting on `start`, or null for an invalid date. */
export function tripDay(start: string, dayNumber: number): Date | null {
  const first = parseDate(start)
  if (!first) return null
  const day = new Date(first)
  day.setDate(first.getDate() + dayNumber - 1)
  return day
}

/** "Sat 26 Dec". */
export function formatDay(date: Date): string {
  return dayFormat.format(date).replace(',', '')
}

/** "Sun 20 Dec – Mon 21 Dec", or null while the date or the length is missing. */
export function dateRange(start: string, days: number | null): string | null {
  const first = parseDate(start)
  if (!first || !days || days < 1 || days > 7) return null
  const last = new Date(first)
  last.setDate(first.getDate() + days - 1)
  const format = (d: Date) => dayFormat.format(d).replace(',', '')
  return days === 1 ? format(first) : `${format(first)} – ${format(last)}`
}

/** A positive amount in lira, or null for anything else, including "15,000" (see budget.ts). */
export function parseBudget(value: string): number | null {
  const normalized = normalizeBudget(value)
  const amount = normalized === null ? NaN : Number(normalized)
  return amount > 0 ? amount : null
}

const wholeLira = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 })
const liraAndKurus = new Intl.NumberFormat('en-GB', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

/** "₺3,000", or "₺3,000.50" when there are kuruş, so the summary shows the entered budget. */
export function formatLira(amount: number): string {
  const format = Number.isInteger(amount) ? wholeLira : liraAndKurus
  return `₺${format.format(amount)}`
}
