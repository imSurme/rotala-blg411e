import { useTexts } from '@/i18n'

/** The weather credit at the end of the notice, not the other mentions of the two services. */
const CREDIT = /(Open-Meteo\.com|MET Norway(?= \(CC BY 4\.0\))|CC BY 4\.0)/
const LINKS: Readonly<Record<string, string>> = {
  'Open-Meteo.com': 'https://open-meteo.com/',
  'MET Norway': 'https://www.met.no/en',
  'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/',
}

/**
 * The paragraphs of the privacy notice, on the registration page and on the account page
 * (NFR-16). The credit links the weather sources and their licence, as their terms ask (EI-10).
 */
export function PrivacyParagraphs() {
  const t = useTexts()
  return t.auth.privacy.map((paragraph) => (
    <p key={paragraph}>
      {/* `split` with a group puts the matches at the odd places. */}
      {paragraph.split(CREDIT).map((part, index) =>
        index % 2 === 0 ? (
          part
        ) : (
          <a key={part} href={LINKS[part]} target="_blank" rel="noreferrer">
            {part}
          </a>
        ),
      )}
    </p>
  ))
}
