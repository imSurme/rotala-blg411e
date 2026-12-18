import { useRef } from 'react'
import { useTexts } from '@/i18n'
import { PLAIN_CONTROLS } from './controls'
import { GlassActionButton } from '../../../vendor/liquid-glass/glass-action-button'

type ActionResult = boolean | (() => void)
type Props = { label: string; busy: boolean; run: () => Promise<ActionResult>; plan?: boolean }

/** FR-21, FR-27. A refusal releases the droplet. On success the sweep opens the
 * new route at its change frame. On refusal restore the whole accessible
 * label in one transition instead of revealing individual letters. */
export function Action({ label, busy, run, plan = false }: Props) {
  const t = useTexts()
  const change = useRef<(() => void) | null>(null)
  async function execute() {
    const result = await run()
    if (!result) throw new Error('Action declined')
    change.current = typeof result === 'function' ? result : null
  }
  function finish() {
    const next = change.current
    change.current = null
    next?.()
  }
  // The kit measures the label through ResizeObserver. Keep a native submit in old clients.
  if (PLAIN_CONTROLS || typeof ResizeObserver === 'undefined') {
    return (
      <button
        type="submit"
        className="primary action"
        disabled={busy}
        aria-busy={busy}
        onClick={() => void execute().then(finish, () => {})}
      >
        {label}
      </button>
    )
  }
  return (
    <GlassActionButton
      type="submit"
      material="tinted"
      size="lg"
      className="glass-submit bg-[#2349b8] text-white"
      aria-label={label}
      disabled={busy}
      onAction={execute}
      pendingLabel={plan ? t.action.planning : t.action.wait}
      successLabel={plan ? t.action.ready : label}
      errorLabel={<span>{label}</span>}
      resetAfter={plan ? 700 : 1}
      sweep={
        plan
          ? { from: 'right', colors: ['#183579', '#2349b8', '#6793df', '#cfdef9'], change: finish }
          : false
      }
    >
      {label}
    </GlassActionButton>
  )
}
