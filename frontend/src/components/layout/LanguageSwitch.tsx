import { chooseLanguage, useLanguage, useTexts, type Language } from '@/i18n'

const LANGUAGES: { value: Language; short: string; name: string }[] = [
  { value: 'en', short: 'EN', name: 'English' },
  { value: 'tr', short: 'TR', name: 'Türkçe' },
]

/**
 * The language of the interface, on every page (NFR-31, #175). Each language is named in itself,
 * so a traveler finds it whatever the page shows now.
 */
export function LanguageSwitch() {
  const t = useTexts()
  const language = useLanguage()
  return (
    <div className="language-switch" role="group" aria-label={t.app.language}>
      {LANGUAGES.map(({ value, short, name }) => (
        <button
          key={value}
          type="button"
          lang={value}
          aria-label={`${short}, ${name}`}
          aria-pressed={language === value}
          onClick={() => chooseLanguage(value)}
        >
          {short}
        </button>
      ))}
    </div>
  )
}
