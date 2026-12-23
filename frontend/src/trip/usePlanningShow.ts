import { useEffect, useState, type RefObject } from 'react'

import galata from '@/assets/galata.webp'
import sophia from '@/assets/sophia.webp'
import mosque from '@/assets/sultanahmet.webp'
import { canMove } from '@/motion/motion'

/** Starts with the panel's own cover (undefined). None of these photos needs a credit line. */
const PHOTOS: readonly (string | undefined)[] = [
  undefined,
  sophia,
  galata,
  mosque,
  `${import.meta.env.BASE_URL}photos/suleymaniye-mosque.webp`,
]
const LINES = 5
/** A faster answer than this changes nothing on the page. */
const START_MS = 1000
const STEP_MS = 4000

/** `held`: the route is ready and about to open, so the panel stays as it is. */
export type PlanningPhase = 'off' | 'on' | 'held'

export interface PlanningShow {
  /** The photo over the panel's cover, or none. */
  photo?: string
  line: number
}

/**
 * What the photo panel shows while a route is planned: a photo and one line that change together
 * every few seconds. They say what Rotala does for every plan, not how far this one is, because
 * the API reports no steps. With reduced motion the first photo and line stay (NFR-20).
 * Implements FR-21.
 */
export function usePlanningShow(phase: PlanningPhase, form: RefObject<HTMLElement | null>) {
  const [show, setShow] = useState<PlanningShow | null>(null)
  if (phase === 'off' && show) setShow(null)

  useEffect(() => {
    if (phase !== 'on') return
    const photos = [...PHOTOS] // without the ones that did not load
    let current = 0
    let line = 0
    let loaded = false
    let loading: HTMLImageElement | undefined

    function loadNext() {
      const index = (current + 1) % photos.length
      const src = photos[index]
      loaded = !src // the cover is on the page already
      if (!src) return
      loading = new Image()
      loading.onload = () => {
        loaded = true
      }
      loading.onerror = () => {
        photos.splice(index, 1)
        loadNext()
      }
      loading.src = src
    }

    function step() {
      if (!canMove()) return
      line = (line + 1) % LINES
      if (loaded) {
        current = (current + 1) % photos.length
        loadNext()
      }
      setShow({ photo: photos[current], line })
      timer = setTimeout(step, STEP_MS)
    }

    let timer = setTimeout(() => {
      setShow({ line })
      bringIntoView(form.current?.querySelector('.destination'))
      if (!canMove()) return
      loadNext()
      timer = setTimeout(step, STEP_MS)
    }, START_MS)

    return () => {
      clearTimeout(timer)
      if (loading) loading.onload = loading.onerror = null
    }
  }, [phase, form])

  return show
}

/**
 * On a phone the panel is above the form, out of sight at the button (NFR-19). Beside the form it
 * is sticky and always in view.
 */
function bringIntoView(panel: Element | null | undefined) {
  if (!panel || getComputedStyle(panel).position === 'sticky') return
  if (panel.getBoundingClientRect().top >= 0) return
  window.scrollTo({ top: 0, behavior: canMove() ? 'smooth' : 'instant' })
}
