/** NFR-20. Read on each interaction so a changed system preference takes effect immediately. */
export function canMove() {
  return (
    typeof Element.prototype.animate === 'function' &&
    !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  )
}

/** UI-03, NFR-20. A dialog unfolds from its control, then folds back on dismissal. */
export function morphDialog(
  dialog: HTMLDialogElement,
  source: DOMRect | undefined,
  closing = false,
) {
  if (!canMove()) return
  const target = dialog.getBoundingClientRect()
  if (!target.width || !target.height) return
  const from = source?.width ? source : target
  const x = from.left - target.left + (from.width - target.width) / 2
  const y = from.top - target.top + (from.height - target.height) / 2
  const w = Math.max(0.12, from.width / target.width)
  const h = Math.max(0.08, from.height / target.height)
  return dialog.animate(
    [
      {
        transform: 'translate(' + x + 'px,' + y + 'px) scale(' + w + ',' + h + ')',
        borderRadius: '80px',
        opacity: 0.4,
      },
      {
        transform: 'translate(' + x * 0.1 + 'px,' + y * 0.1 + 'px) scale(.88,.82)',
        opacity: 1,
        offset: 0.48,
      },
      { transform: 'scale(1.012)', offset: 0.8 },
      { transform: 'none' },
    ],
    {
      duration: closing ? 205 : 430,
      easing: closing ? 'ease-in' : 'cubic-bezier(.22,.75,.23,1)',
      direction: closing ? 'reverse' : 'normal',
    },
  )
}

/** NFR-20. Respect a switch to reduced motion even during an in-flight route edit. */
export function watchMotion(animations: Animation[]) {
  if (!animations.length) return
  const preference = window.matchMedia?.('(prefers-reduced-motion: reduce)')
  if (!preference) return
  const cancel = () => {
    if (preference.matches) animations.forEach((animation) => animation.cancel())
  }
  preference.addEventListener('change', cancel)
  void Promise.allSettled(animations.map((animation) => animation.finished)).then(() => {
    preference.removeEventListener('change', cancel)
  })
}
