import { texts } from '@/i18n'
import { formatLira } from '@/trip/summary'

/** FR-54–55. Unknown never reads as free. */
export function cost(value: string | null) {
  const { unknown, free } = texts().common
  return value === null ? unknown : Number(value) === 0 ? free : formatLira(Number(value))
}
/** NFR-31. Minutes start at midnight, including overnight visits. */
export function clock(minute: number) {
  const m = minute % 1440
  return (
    String(Math.floor(m / 60)).padStart(2, '0') +
    ':' +
    String(m % 60).padStart(2, '0') +
    (minute >= 1440 ? ' (+1)' : '')
  )
}

/** A decimal amount of lira in kuruş, so sums are exact (NFR-28). */
export function kurus(amount: string): number {
  return Math.round(Number(amount) * 100)
}
