import { CheckIcon } from '@phosphor-icons/react'
import { useState, type FormEvent } from 'react'

import { getPreferences, savePreferences, type Preferences } from '@/api/accountData'
import { messageText, useTexts } from '@/i18n'
import { InterestIcon } from '@/trip/icons'
import { BUDGET_LEVELS, INTERESTS, PACES, TRANSPORT_MODES } from '@/trip/types'

import { AccountSection, WhenLoaded } from './AccountSection'
import { useAccountData } from './useAccountData'

type OnSaved = (preferences: Preferences) => void

/** The usual pace, spending style, transport and interests of a trip. Implements FR-77. */
export function PreferencesForm({ onSaved }: { onSaved: OnSaved }) {
  const t = useTexts()
  const { state, reload } = useAccountData(getPreferences)
  return (
    <AccountSection
      id="preferences"
      title={t.account.preferences.title}
      hint={t.account.preferences.hint}
    >
      <WhenLoaded state={state} reload={reload}>
        {(preferences) => <Fields initial={preferences} onSaved={onSaved} />}
      </WhenLoaded>
    </AccountSection>
  )
}

function Fields({ initial, onSaved }: { initial: Preferences; onSaved: OnSaved }) {
  const t = useTexts()
  const [values, setValues] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string>()
  const [saved, setSaved] = useState(false)

  function change(next: Partial<Preferences>) {
    setValues((current) => ({ ...current, ...next }))
    setSaved(false)
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setProblem(undefined)
    setSaved(false)
    const result = await savePreferences(values)
    setBusy(false)
    if (!result.ok) return setProblem(result.message)
    onSaved(result.data)
    setSaved(true)
  }

  return (
    <form className="preferences-form" onSubmit={save}>
      <Choice
        id="preferred-pace"
        label={t.form.pace}
        options={PACES}
        names={t.form.paces}
        value={values.pace}
        onChange={(pace) => change({ pace })}
      />
      <Choice
        id="preferred-budget"
        label={t.form.budgetLevel}
        options={BUDGET_LEVELS}
        names={t.form.budgetLevels}
        value={values.budget_level}
        onChange={(budget_level) => change({ budget_level })}
      />
      <Choice
        id="preferred-transport"
        label={t.form.transportMode}
        options={TRANSPORT_MODES}
        names={t.form.transportModes}
        value={values.transport_mode}
        onChange={(transport_mode) => change({ transport_mode })}
      />
      <fieldset className="field">
        <legend>{t.form.interests}</legend>
        <div className="pills">
          {INTERESTS.map((interest) => {
            const checked = values.interests.includes(interest)
            return (
              <label key={interest} className="pill">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() =>
                    change({
                      interests: checked
                        ? values.interests.filter((i) => i !== interest)
                        : INTERESTS.filter((i) => i === interest || values.interests.includes(i)),
                    })
                  }
                />
                <InterestIcon interest={interest} />
                {t.categories[interest]}
                {checked && <CheckIcon size={14} weight="bold" aria-hidden="true" />}
              </label>
            )
          })}
        </div>
      </fieldset>
      {problem && (
        <p role="alert" className="form-error">
          {messageText(problem)}
        </p>
      )}
      {saved && <p role="status">{t.account.preferences.saved}</p>}
      <div>
        <button type="submit" className="secondary" disabled={busy}>
          {t.common.save}
        </button>
      </div>
    </form>
  )
}

interface ChoiceProps<V extends string> {
  id: string
  label: string
  options: readonly V[]
  names: Record<V, string>
  value: V | null
  onChange: (value: V | null) => void
}

/** A list with "No preference" first; a radio group could not be emptied again. */
function Choice<V extends string>({ id, label, options, names, value, onChange }: ChoiceProps<V>) {
  const t = useTexts()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        className="input"
        value={value ?? ''}
        onChange={(e) => onChange(options.find((option) => option === e.target.value) ?? null)}
      >
        <option value="">{t.account.preferences.none}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {names[option]}
          </option>
        ))}
      </select>
    </div>
  )
}
