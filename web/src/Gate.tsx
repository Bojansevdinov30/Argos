import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

type Problem = 'gate.wrongCode' | 'gate.unavailable'

/** The access-code gate: the one screen open without a session. */
export function Gate() {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [checking, setChecking] = useState(false)
  const [problem, setProblem] = useState<Problem | null>(null)

  async function enter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setChecking(true)
    setProblem(null)
    try {
      const response = await fetch('/api/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      })
      if (response.ok) {
        window.location.assign(pageAskedFor())
        return
      }
      setProblem(response.status === 401 ? 'gate.wrongCode' : 'gate.unavailable')
    } catch {
      setProblem('gate.unavailable')
    }
    setChecking(false)
  }

  return (
    <main className="gate">
      <h1>{t('gate.title')}</h1>
      <p>{t('gate.intro')}</p>
      <form className="gate__form" onSubmit={(event) => void enter(event)}>
        <label htmlFor="access-code">{t('gate.codeLabel')}</label>
        <input
          id="access-code"
          name="code"
          type="password"
          autoComplete="current-password"
          required
          value={code}
          onChange={(event) => setCode(event.target.value)}
          aria-invalid={problem === 'gate.wrongCode'}
          aria-describedby={problem ? 'gate-problem' : undefined}
        />
        <button type="submit" disabled={checking}>
          {checking ? t('gate.submitting') : t('gate.submit')}
        </button>
        {problem && (
          <p id="gate-problem" role="alert" className="gate__problem">
            {t(problem)}
          </p>
        )}
      </form>
    </main>
  )
}

/** The page the visitor asked for before the gate sent them here, if it is a page of ours. */
function pageAskedFor(): string {
  const next = new URLSearchParams(window.location.search).get('next') ?? ''
  const isOurs = next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\')
  return isOurs ? next : '/'
}
