import { useTranslation } from 'react-i18next'
import { LANGUAGES, nameOf } from './i18n.ts'

/**
 * The demo banner (ADR-0001), the app's name, the search box and the language switcher, on
 * every screen.
 */
export function Header({ searchQuery }: { searchQuery?: string }) {
  const { t, i18n } = useTranslation()

  return (
    <header className="header">
      <p className="header__banner">{t('banner.demo')}</p>
      <div className="header__bar">
        <span className="header__brand">{t('app.name')}</span>
        <nav className="header__nav" aria-label={t('nav.label')}>
          <a href="/">{t('nav.lists')}</a>
          <a href="/model">{t('nav.model')}</a>
          <a href="/sandbox">{t('nav.sandbox')}</a>
        </nav>
        {searchQuery !== undefined && (
          <search className="header__search">
            <form action="/search" method="get">
              <label htmlFor="search" className="visually-hidden">
                {t('search.label')}
              </label>
              <input
                id="search"
                name="q"
                type="search"
                defaultValue={searchQuery}
                placeholder={t('search.placeholder')}
              />
              <button type="submit">{t('search.submit')}</button>
            </form>
          </search>
        )}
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
