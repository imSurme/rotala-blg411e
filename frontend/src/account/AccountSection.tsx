import type { ReactNode } from 'react'

import { messageText, useTexts } from '@/i18n'

import type { Loaded } from './useAccountData'

interface AccountSectionProps {
  /** Names the heading and the style hook, e.g. `trips`. */
  id: string
  title: string
  hint?: string
  children: ReactNode
}

/** One card of the account page, UI-08 (CR-19). */
export function AccountSection({ id, title, hint, children }: AccountSectionProps) {
  return (
    <section className="account-section" data-section={id} aria-labelledby={`account-${id}`}>
      <h2 id={`account-${id}`} tabIndex={-1}>
        {title}
      </h2>
      {hint && <p className="hint">{hint}</p>}
      {children}
    </section>
  )
}

/** The section's content once it is loaded; until then a status, or the problem and a new try. */
export function WhenLoaded<T>({
  state,
  reload,
  children,
}: {
  state: Loaded<T>
  reload: () => void
  children: (data: T) => ReactNode
}) {
  const t = useTexts()
  if (state.status === 'loading') {
    return (
      <p role="status" className="hint">
        {t.account.loading}
      </p>
    )
  }
  if (state.status === 'failed') {
    return (
      <div role="alert" className="form-error routes-problem">
        <span>{messageText(state.message)}</span>
        <button type="button" className="inline-link" onClick={reload}>
          {t.common.tryAgain}
        </button>
      </div>
    )
  }
  return children(state.data)
}
