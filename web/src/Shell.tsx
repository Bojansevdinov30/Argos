import { useTranslation } from 'react-i18next'

/** The app shell, behind the gate. Empty for now: later screens fill it. */
export function Shell() {
  const { t } = useTranslation()

  return (
    <main className="shell">
      <h1>{t('shell.title')}</h1>
      <p>{t('shell.empty')}</p>
    </main>
  )
}
