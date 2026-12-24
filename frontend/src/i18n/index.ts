/**
 * The language of the interface (NFR-31, #175): English until the traveler chooses Turkish. The
 * choice belongs to the browser, not to the account, so it also holds on the login page and after
 * a log out. A browser that blocks storage keeps it until the page is closed.
 */
import { useSyncExternalStore } from 'react'

import { en, type Texts } from './en'
import { tr } from './tr'

export type { Texts }
export type Language = 'en' | 'tr'
export const TEXTS: Readonly<Record<Language, Texts>> = { en, tr }

const KEY = 'rotala.language'
const listeners = new Set<() => void>()

function stored(): Language {
  try {
    return localStorage.getItem(KEY) === 'tr' ? 'tr' : 'en'
  } catch {
    return 'en'
  }
}

let current = stored()

function show(language: Language) {
  current = language
  // Screen readers and the browser's own texts follow the page's language (NFR-20).
  document.documentElement.lang = language
  listeners.forEach((listener) => listener())
}
show(current)

/** Another tab changed the language. */
window.addEventListener('storage', (event) => {
  if (event.key === KEY || event.key === null) show(stored())
})

export const language = (): Language => current

/** The texts of the chosen language, for code outside a component. */
export const texts = (): Texts => TEXTS[current]

export function chooseLanguage(next: Language) {
  try {
    localStorage.setItem(KEY, next)
  } catch {
    // Storage blocked: the choice holds for this page.
  }
  show(next)
}

/** Calls `listener` when another language is chosen; the result ends that. */
export function onLanguage(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

export const useLanguage = (): Language => useSyncExternalStore(onLanguage, language)

/** The texts for a component, which renders again when the language changes. */
export const useTexts = (): Texts => TEXTS[useLanguage()]

type Key = keyof Texts['messages']
const PLACEHOLDER = /\{(\w+)\}/g

/** Each English message as a pattern, with the names of its values in order. */
const PATTERNS = (Object.keys(en.messages) as Key[]).map((key) => {
  const names: string[] = []
  const source = en.messages[key]
    .replace(/[.*+?^$()|[\]\\]/g, '\\$&')
    .replace(PLACEHOLDER, (_, name: string) => {
      names.push(name)
      return '(.+?)'
    })
  return { key, names, pattern: new RegExp(`^${source}$`) }
})

/**
 * A message kept on the page, in the chosen language. The page keeps the English text, which is
 * also what the API sends; a text that is not in the files is shown as it came, because an
 * English reason helps more than none.
 */
export function messageText(message: string): string {
  if (current === 'en') return message
  const t = texts()
  for (const { key, names, pattern } of PATTERNS) {
    const match = pattern.exec(message)
    if (!match) continue
    return t.messages[key].replace(PLACEHOLDER, (_, name: string) => {
      const value = match[names.indexOf(name) + 1]
      const counted = t.values[name as keyof Texts['values']]
      return counted ? counted(value) : value
    })
  }
  return message
}

/** A place's name: the Turkish one in Turkish, the English one, when there is one, in English. */
export const placeName = (place: { name: string; name_en?: string | null }): string =>
  current === 'tr' ? place.name : (place.name_en ?? place.name)
