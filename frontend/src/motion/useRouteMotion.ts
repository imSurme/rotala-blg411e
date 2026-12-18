import { useLayoutEffect, useRef } from 'react'
import { canMove, watchMotion } from './motion'

interface Snapshot {
  day: number
  group: HTMLElement
  reserve: number
  tops: Map<HTMLElement, number>
  values: Map<HTMLElement, string>
}

const fadeMs = 420
const slideMs = 490
const easing = 'cubic-bezier(.22,.74,.24,1)'

/** FR-48, FR-50–53, NFR-20. Capture confirmed edits after any scrolling during the request. */
export function useRouteMotion(version: number, day: number) {
  const list = useRef<HTMLDivElement>(null)
  const previous = useRef<Snapshot | null>(null)
  function capture() {
    const group = list.current?.querySelector<HTMLElement>('.stop-list')
    if (!group || !group.offsetHeight || !canMove()) return
    const tops = new Map<HTMLElement, number>()
    const origin = group.getBoundingClientRect().top
    for (const row of group.querySelectorAll<HTMLElement>('.stop:not(.stop-exit)')) {
      tops.set(row, row.getBoundingClientRect().top - origin)
    }
    const values = new Map<HTMLElement, string>()
    group.closest('.route-layout')?.querySelectorAll<HTMLElement>('.stat-value').forEach((stat) => {
      values.set(stat, stat.textContent ?? '')
    })
    // Prevent the browser from clamping scrollY when the last screenful becomes shorter.
    const below = document.documentElement.scrollHeight - window.innerHeight - window.scrollY
    const reserve = Math.max(0, Math.ceil(group.offsetHeight - Math.max(0, below)))
    group.style.minHeight = reserve + 'px'
    previous.current = { day, tops, values, group, reserve }
  }

  useLayoutEffect(() => {
    const snapshot = previous.current
    previous.current = null
    if (!snapshot) return
    const { group, reserve, tops, values } = snapshot
    if (!group.isConnected || day !== snapshot.day || !canMove()) {
      group.style.removeProperty('min-height')
      return
    }
    const origin = group.getBoundingClientRect().top
    const rows = Array.from(group.querySelectorAll<HTMLElement>('.stop'), (row) => {
      const oldTop = tops.get(row)
      const rect = row.getBoundingClientRect()
      return { row, delta: oldTop == null ? null : oldTop - (rect.top - origin) }
    })
    const animations: Animation[] = []
    const exits: HTMLElement[] = []
    for (const [row, top] of tops) {
      if (row.isConnected || !row.hasAttribute('data-visit')) continue
      // The new route is already accessible. Only a non-interactive copy fades away.
      const exit = row.cloneNode(true) as HTMLElement
      exit.classList.add('stop-exit')
      exit.inert = true
      exit.setAttribute('aria-hidden', 'true')
      exit.style.top = top + 'px'
      group.prepend(exit)
      exits.push(exit)
      const fade = exit.animate(
        [{ opacity: 1 }, { opacity: 0, transform: 'scale(.975) translateY(-5px)' }],
        { duration: fadeMs, easing: 'ease-in-out', fill: 'forwards' },
      )
      fade.onfinish = fade.oncancel = () => exit.remove()
      animations.push(fade)
    }
    const delay = exits.length ? fadeMs - 70 : 0
    // Release the spare space as the user scrolls back up, never by moving the viewport.
    const scrollStart = window.scrollY
    let remaining = reserve
    function release() {
      const needed = reserve - (scrollStart - window.scrollY)
      if (needed >= remaining) return
      remaining = needed
      if (remaining <= 0) {
        group.style.removeProperty('min-height')
        window.removeEventListener('scroll', release)
      } else {
        group.style.minHeight = remaining + 'px'
      }
    }
    if (reserve && exits.length) window.addEventListener('scroll', release, { passive: true })
    else group.style.removeProperty('min-height')
    for (const [stat, old] of values) {
      if (stat.isConnected && stat.textContent !== old) {
        animations.push(stat.animate(
          [{ color: '#2459cd', transform: 'translateY(4px)' }, { transform: 'translateY(0)' }],
          { duration: 600, delay, easing: 'ease-out' },
        ))
      }
    }
    for (const { row, delta } of rows) {
      if (delta === 0) continue
      animations.push(row.animate(
        [
          { transform: 'translateY(' + (delta ?? 14) + 'px)', opacity: delta == null ? 0 : 1 },
          { transform: 'translateY(0)', opacity: 1 },
        ],
        { id: 'stop-slide', duration: delta == null ? 320 : slideMs, delay, easing, fill: 'backwards' },
      ))
    }
    watchMotion(animations)
    return () => {
      window.removeEventListener('scroll', release)
      if (previous.current?.group !== group) group.style.removeProperty('min-height')
      animations.forEach((animation) => animation.cancel())
      exits.forEach((exit) => exit.remove())
    }
  }, [version, day])

  return { list, capture }
}
