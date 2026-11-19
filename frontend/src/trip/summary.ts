/** Formatting for the trip summary card. */

const dayFormat = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })

function parseDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match) return null
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return Number.isNaN(date.getTime()) ? null : date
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

/** A positive amount in lira, or null for anything else. */
export function parseBudget(value: string): number | null {
  const amount = Number(value.replace(',', '.'))
  return value.trim() !== '' && Number.isFinite(amount) && amount > 0 ? amount : null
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
