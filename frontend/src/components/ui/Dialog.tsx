import { morphDialog } from '@/motion/motion'
import { useLayoutEffect, useId, useRef, type ReactNode } from 'react'
import { useTexts } from '@/i18n'
import { XIcon } from '@phosphor-icons/react'

/** Native dialog keeps focus within the sheet and restores the opener on Escape (NFR-20). */
export function Dialog({
  title,
  onDismiss,
  children,
}: {
  title: string
  onDismiss: () => void
  children: ReactNode
}) {
  const t = useTexts()
  const id = useId(),
    ref = useRef<HTMLDialogElement>(null)
  const opener = useRef<HTMLElement | null>(null)
  const transition = useRef<Animation | undefined>(undefined)
  const closing = useRef(false)
  function dismiss() {
    if (closing.current || !ref.current) return
    transition.current?.cancel()
    const animation = morphDialog(ref.current, opener.current?.getBoundingClientRect(), true)
    if (!animation) {
      onDismiss()
      return
    }
    closing.current = true
    ref.current.dataset.closing = ''
    transition.current = animation
    animation.onfinish = onDismiss
  }
  useLayoutEffect(() => {
    const d = ref.current!
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const origin = opener.current?.getBoundingClientRect()
    if (d.showModal) d.showModal()
    else d.setAttribute('open', '')
    transition.current = morphDialog(d, origin)
    return () => {
      transition.current?.cancel()
      d.close?.()
    }
  }, [])
  return (
    <dialog
      aria-labelledby={id}
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        dismiss()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) dismiss()
      }}
    >
      <section>
        <header className="dialog-head">
          <h2 id={id}>{title}</h2>
          <button className="round" aria-label={t.common.close} type="button" onClick={dismiss}>
            <XIcon />
          </button>
        </header>
        {children}
      </section>
    </dialog>
  )
}
