import { useLayoutEffect, useRef } from 'react'
import { canMove } from './motion'

interface Snapshot {
  day: number
  tops: Map<HTMLElement, number>
  values: Map<HTMLElement, string>
}

/** FR-48, FR-50–53, NFR-20. Capture only on a successful edit, after any scrolling during the request. */
export function useRouteMotion(version: number, day: number) {
  const list = useRef<HTMLDivElement>(null)
  const previous = useRef<Snapshot | null>(null)
  function capture() {
    if (!list.current || !canMove()) return
    const tops = new Map<HTMLElement, number>()
    for (const row of list.current.querySelectorAll<HTMLElement>('.stop')) {
      tops.set(row, row.getBoundingClientRect().top)
    }
    const values = new Map<HTMLElement, string>()
    const layout = list.current.closest('.route-layout')
    layout?.querySelectorAll<HTMLElement>('.stat-value').forEach((stat) => {
      values.set(stat, stat.textContent ?? '')
    })
    previous.current = { day, tops, values }
  }

  useLayoutEffect(() => {
    const snapshot = previous.current
    previous.current = null
    if (!list.current || snapshot?.day !== day || !canMove()) return
    const rows = Array.from(list.current.querySelectorAll<HTMLElement>('.stop'), (row) => {
      const oldTop = snapshot.tops.get(row)
      const rect = row.getBoundingClientRect()
      return { row, height: rect.height, delta: oldTop == null ? null : oldTop - rect.top }
    })
    const animations: Animation[] = []
    for (const [stat, old] of snapshot.values) {
      if (stat.isConnected && stat.textContent !== old) {
        animations.push(stat.animate(
          [{ color: '#2459cd', transform: 'translateY(4px)' }, { transform: 'translateY(0)' }],
          { duration: 600, easing: 'ease-out' },
        ))
      }
    }
    for (const { row, height, delta } of rows) {
      if (!height || delta === 0) continue
      const entering = delta == null
      const movement = row.animate(
        [
          { transform: 'translateY(' + (delta ?? 14) + 'px)', opacity: entering ? 0 : 1 },
          { transform: 'translateY(0)', opacity: 1 },
        ],
        { duration: entering ? 320 : 430, easing: 'cubic-bezier(.2,.8,.24,1)' },
      )
      animations.push(movement)
    }
    return () => animations.forEach((animation) => animation.cancel())
  }, [version, day])

  return { list, capture }
}
