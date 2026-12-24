import { getUsage } from '@/api/accountData'
import { useTexts } from '@/i18n'

import { AccountSection, WhenLoaded } from './AccountSection'
import { useAccountData } from './useAccountData'

/** How many routes and assistant messages are left today. Implements FR-73 and FR-29. */
export function DailyUsage() {
  const t = useTexts()
  const { state, reload } = useAccountData(getUsage)
  return (
    <AccountSection id="usage" title={t.account.usage.title}>
      <WhenLoaded state={state} reload={reload}>
        {(usage) => (
          <>
            <div className="usage-rows">
              {(['routes', 'messages'] as const).map((kind) => {
                const { left, limit } = usage[kind]
                const text = t.account.usage.left(left, limit)
                return (
                  <div key={kind} className="usage-row">
                    <span id={`usage-${kind}`}>{t.account.usage[kind]}</span>
                    <strong aria-hidden="true">{text}</strong>
                    <progress
                      aria-labelledby={`usage-${kind}`}
                      aria-valuetext={text}
                      value={left}
                      max={limit}
                    />
                  </div>
                )
              })}
            </div>
            <p className="hint">{t.account.usage.hint}</p>
          </>
        )}
      </WhenLoaded>
    </AccountSection>
  )
}
