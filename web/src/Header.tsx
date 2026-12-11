import { useTranslation } from 'react-i18next'
import { LANGUAGES, nameOf } from './i18n.ts'

/** The demo banner (ADR-0001), the app's name and the language switcher, on every screen. */
export function Header() {
  const { t, i18n } = useTranslation()

  return (
    <header className="header">
      <p className="header__banner">{t('banner.demo')}</p>
      <div className="header__bar">
        <span className="header__brand">{t('app.name')}</span>
        <label htmlFor="language" className="visually-hidden">
          {t('language.label')}
        </label>
        <select
          id="language"
          className="header__language"
          value={i18n.resolvedLanguage}
          onChange={(event) => void i18n.changeLanguage(event.target.value)}
        >
          {LANGUAGES.map((language) => (
            <option key={language} value={language} lang={language}>
              {nameOf(language)}
            </option>
          ))}
        </select>
      </div>
    </header>
  )
}
