import { useLayoutEffect, useRef, useState } from 'react'

import { canMove, watchMotion } from '@/motion/motion'

const FADE_MS = 1200

/**
 * The photos over the panel's cover while a route is planned (FR-21). A new photo fades in over
 * the last one; without a photo the last one fades out and the cover is back.
 */
export function PlanningPhotos({ photo, active }: { photo?: string; active: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const [layers, setLayers] = useState<string[]>([])
  if (photo && layers.at(-1) !== photo) setLayers([...layers.slice(-1), photo])

  useLayoutEffect(() => {
    const top = box.current?.lastElementChild
    if (!top) return
    let current = true
    let frame = 0
    const settle = () => {
      cancelAnimationFrame(frame)
      if (current) setLayers(photo ? [photo] : [])
    }
    if (!canMove() || top.closest('[hidden]')) return settle()

    const fade = top.animate(
      { opacity: photo ? [0, 1] : [1, 0] },
      { duration: FADE_MS, easing: 'ease-in-out', fill: photo ? 'none' : 'forwards' },
    )
    watchMotion([fade])
    // The glass card paints what is behind it only when it is told to.
    const cards = box.current!.parentElement!.querySelectorAll('[data-glass-host]')
    frame = requestAnimationFrame(function repaint() {
      cards.forEach((card) => card.dispatchEvent(new Event('glass-measure')))
      frame = requestAnimationFrame(repaint)
    })
    fade.finished.then(settle, settle)
    return () => {
      current = false
      cancelAnimationFrame(frame)
      fade.cancel()
    }
  }, [photo])

  return (
    <div ref={box} className="planning-photos" data-on={active || undefined}>
      {layers.map((src) => (
        <img key={src} src={src} alt="" />
      ))}
    </div>
  )
}
