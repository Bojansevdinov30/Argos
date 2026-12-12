import { useTranslation } from 'react-i18next'
import logo from './assets/argos-logo.png'
import { SANDBOX_ONLY } from './features.ts'
import { LANGUAGES, nameOf } from './i18n.ts'

/** Which of the header's sections the address is in, if any. */
function currentSection(path: string): 'lists' | 'model' | 'sandbox' | null {
  if (path === '/' || path === '') return 'lists'
  if (/^\/model\/?$/.test(path)) return 'model'
  if (/^\/sandbox\/?$/.test(path)) return 'sandbox'
  return null
}

/**
 * The demo banner (ADR-0001), the app's name, the search box and the language switcher, on
 * every screen.
 */
export function Header({ searchQuery }: { searchQuery?: string }) {
  const { t, i18n } = useTranslation()
  const current = currentSection(window.location.pathname)
  const sections = [
    { id: 'lists', href: '/' },
    { id: 'model', href: '/model' },
    { id: 'sandbox', href: '/sandbox' },
  ] as const

  return (
    <header className="header">
      <p className="header__banner">{t('banner.demo')}</p>
      <div className="header__bar">
        <a className="header__brand" href="/">
          <img src={logo} alt={t('app.name')} width="156" height="50" />
        </a>
        {!SANDBOX_ONLY && (
          <nav className="header__nav" aria-label={t('nav.label')}>
            {sections.map((section) => (
              <a
                key={section.id}
                href={section.href}
                aria-current={current === section.id ? 'page' : undefined}
              >
                {t(`nav.${section.id}`)}
              </a>
            ))}
          </nav>
        )}
        {!SANDBOX_ONLY && searchQuery !== undefined && (
          <search className="header__search">
            <form action="/search" method="get">
              <label htmlFor="search" className="visually-hidden">
                {t('search.label')}
              </label>
              <svg
                className="header__search-icon"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <circle cx="7" cy="7" r="4.75" />
                <path d="m10.5 10.5 3.25 3.25" />
              </svg>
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
