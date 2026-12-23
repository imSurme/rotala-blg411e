import { useState } from 'react'

import { getAccountExport } from '@/api/accountData'
import { messageText, useTexts } from '@/i18n'
import { todayInIstanbul } from '@/trip/summary'

import { AccountSection } from './AccountSection'

/** Saves `data` as a file through a link, the way every browser allows without a server. */
function saveAsFile(name: string, data: unknown) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
  )
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

/**
 * What Rotala stores, what never goes to the AI (NFR-15), the whole privacy notice (NFR-16) and a
 * download of the traveler's data. The account's deletion follows below it (FR-17).
 * Implements CR-19.
 */
export function DataPrivacy() {
  const t = useTexts()
  const texts = t.account.data
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string>()
  const [ready, setReady] = useState(false)

  async function download() {
    setBusy(true)
    setProblem(undefined)
    setReady(false)
    const result = await getAccountExport()
    setBusy(false)
    if (!result.ok) return setProblem(result.message)
    saveAsFile(`rotala-${todayInIstanbul()}.json`, result.data)
    setReady(true)
  }

  return (
    <AccountSection id="data" title={texts.title}>
      <div className="data-lists">
        <div>
          <h3>{texts.storedTitle}</h3>
          <ul>
            {texts.stored.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div>
          <h3>{texts.notSentTitle}</h3>
          <ul>
            {texts.notSent.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      </div>
      <p className="hint">{texts.typed}</p>
      <details className="data-notice">
        <summary>{texts.notice}</summary>
        {t.auth.privacy.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
      </details>
      <div className="account-actions">
        <button
          type="button"
          className="secondary"
          disabled={busy}
          aria-describedby="data-download-hint"
          onClick={() => void download()}
        >
          {busy ? texts.downloading : texts.download}
        </button>
      </div>
      <p id="data-download-hint" className="hint">
        {texts.downloadHint}
      </p>
      {ready && <p role="status">{texts.ready}</p>}
      {problem && (
        <p role="alert" className="form-error">
          {messageText(problem)}
        </p>
      )}
    </AccountSection>
  )
}
