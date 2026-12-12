import { useTranslation } from 'react-i18next'
import type { Texts } from './Evidence.tsx'

/** The text in the visitor's language, or in Macedonian while it has none. */
export function useInLanguage() {
  const { i18n } = useTranslation()
  return (texts: Texts): string => {
    const language = i18n.resolvedLanguage
    const text = language === 'en' ? texts.en : language === 'sq' ? texts.sq : texts.mk
    return text ?? texts.mk
  }
}
