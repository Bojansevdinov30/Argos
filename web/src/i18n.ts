import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import mk from './locales/mk.json'
import sq from './locales/sq.json'

// All UI text comes from these catalogues. Macedonian is the default and the source
// every other catalogue translates (see "Add or translate a UI string" in the README).
type Catalogue = { [key: string]: string | Catalogue }

const DEFAULT_LANGUAGE = 'mk'
const CATALOGUES: Record<string, Catalogue> = { mk, en, sq }
const STORAGE_KEY = 'argos.language'

/** The languages the switcher offers: those whose catalogue has every Macedonian string. */
export const LANGUAGES = Object.keys(CATALOGUES).filter((language) =>
  translatesEverything(CATALOGUES[language], mk),
)

/** A language's own name for itself, from its own catalogue: what the switcher shows. */
export function nameOf(language: string): string {
  return i18n.getFixedT(language)('language.name')
}

function translatesEverything(catalogue: Catalogue, source: Catalogue): boolean {
  return Object.entries(source).every(([key, text]) => {
    const translated = catalogue[key]
    return typeof text === 'string'
      ? typeof translated === 'string' && translated.trim() !== ''
      : typeof translated === 'object' && translatesEverything(translated, text)
  })
}

function rememberedLanguage(): string | undefined {
  try {
    const language = localStorage.getItem(STORAGE_KEY)
    return language !== null && LANGUAGES.includes(language) ? language : undefined
  } catch {
    return undefined // Storage can be blocked; then every visit starts in Macedonian.
  }
}

function applyLanguage(language: string): void {
  document.documentElement.lang = language
  document.title = i18n.t('app.title')
  try {
    localStorage.setItem(STORAGE_KEY, language)
  } catch {
    // Storage can be blocked; the choice then lasts until the page is left.
  }
}

i18n.on('languageChanged', applyLanguage)

void i18n.use(initReactI18next).init({
  resources: Object.fromEntries(
    Object.entries(CATALOGUES).map(([language, translation]) => [language, { translation }]),
  ),
  lng: rememberedLanguage() ?? DEFAULT_LANGUAGE,
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: LANGUAGES,
  initAsync: false,
  returnEmptyString: false,
  interpolation: { escapeValue: false }, // React escapes already.
})
