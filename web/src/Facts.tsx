import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Loading } from './api.ts'
import { useFormat } from './format.ts'

/** One labelled fact of a list of facts (`<dl className="facts">`). */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="facts__fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

/** A moment, as the date and time in Skopje. */
export function DateTime({ value }: { value: string | null }) {
  const { t } = useTranslation()
  const format = useFormat()
  if (value === null) return t('common.noDate')
  return <time dateTime={value}>{format.dateTime(value)}</time>
}

/** A calendar day, such as the day a Contract was signed. */
export function Day({ value }: { value: string | null }) {
  const { t } = useTranslation()
  const format = useFormat()
  if (value === null) return t('common.noDate')
  return <time dateTime={value}>{format.date(value)}</time>
}

/** When a snapshot of a portal page was fetched, and the SHA-256 of its body: what proves
 * what the portal showed. */
export function SnapshotFacts({ fetchedAt, contentHash }: { fetchedAt: string; contentHash: string }) {
  const { t } = useTranslation()
  return (
    <dl className="facts">
      <Fact label={t('source.fetched')}>
        <DateTime value={fetchedAt} />
      </Fact>
      <Fact label={t('source.hash')}>
        <code className="hash">{contentHash}</code>
      </Fact>
    </dl>
  )
}

type Texts = {
  loading: string
  notFound: string
  notFoundHelp: string
  failed: string
  failedHelp: string
}

/** What a page shows while its data loads, or when it can't. */
export function NotLoaded({
  status,
  texts,
}: {
  status: Exclude<Loading<unknown>['status'], 'loaded'>
  texts: Texts
}) {
  switch (status) {
    case 'loading':
      return (
        <main className="page">
          <output>{texts.loading}</output>
        </main>
      )
    case 'notFound':
      return (
        <main className="page">
          <h1>{texts.notFound}</h1>
          <p>{texts.notFoundHelp}</p>
        </main>
      )
    case 'failed':
      return (
        <main className="page">
          <h1>{texts.failed}</h1>
          <p role="alert">{texts.failedHelp}</p>
        </main>
      )
  }
}
