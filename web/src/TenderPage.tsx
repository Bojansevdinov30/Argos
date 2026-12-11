import { type ReactNode, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useFormat } from './format.ts'

/** A Tender as GET /api/tenders/{id} returns it. */
type Tender = {
  id: string
  notice_number: string
  subject: string
  buyer: { id: string; name: string; address: string | null; city: string | null }
  procedure_type: string
  contract_type: string | null
  cpv_codes: string[]
  estimated_value: number | null
  published_at: string | null
  bid_deadline: string | null
  is_divided: boolean
  has_e_auction: boolean
  is_framework_agreement: boolean
  lots: { number: number; subject: string }[]
  portal_url: string
  snapshot: { fetched_at: string; content_hash: string; entry_hash: string }
}

type State =
  | { status: 'loading' }
  | { status: 'notFound' }
  | { status: 'failed' }
  | { status: 'loaded'; tender: Tender }

// The Procedure Types and contract types the catalogues name; any other code shows as is.
const PROCEDURE_TYPES = [
  'Open',
  'Restricted',
  'ProcedureForTalkingWithPreviousAnnouncement',
  'CompetitiveDialogue',
  'BidForChoosingIdealSolution',
  'ProcedureForTalkingWithoutPreviousAnnouncement',
  'QualificationSystem',
  'ProcedureWithoutPreviousAnnouncement',
  'LowEstimatedValueProcedure',
  'SimplifiedOpenProcedure',
  'ConcurrentNegotiation',
  'InovationalPartnership',
  'SpecialServices',
  'LowEstimatedValueProcedureEMarket',
] as const
const CONTRACT_TYPES = ['Goods', 'Services', 'Works'] as const

/** One Tender: its facts, its Lots, and where the data came from. */
export function TenderPage({ id }: { id: string }) {
  const { t } = useTranslation()
  const [state, setState] = useState<State>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    void loadTender(id, controller.signal).then((next) => {
      if (next) setState(next)
    })
    return () => controller.abort()
  }, [id])

  switch (state.status) {
    case 'loading':
      return (
        <main className="tender">
          <output>{t('tender.loading')}</output>
        </main>
      )
    case 'notFound':
      return (
        <main className="tender">
          <h1>{t('tender.notFound')}</h1>
          <p>{t('tender.notFoundHelp')}</p>
        </main>
      )
    case 'failed':
      return (
        <main className="tender">
          <h1>{t('tender.failed')}</h1>
          <p role="alert">{t('tender.failedHelp')}</p>
        </main>
      )
    case 'loaded':
      return <TenderDetail tender={state.tender} />
  }
}

function TenderDetail({ tender }: { tender: Tender }) {
  const { t } = useTranslation()
  const format = useFormat()
  const buyerPlace = [tender.buyer.address, tender.buyer.city].filter(Boolean).join(', ')

  function procedureTypeName(code: string): string {
    const known = PROCEDURE_TYPES.find((type) => type === code)
    return known ? t(`procedureType.${known}`) : code
  }

  function contractTypeName(code: string): string {
    const known = CONTRACT_TYPES.find((type) => type === code)
    return known ? t(`contractType.${known}`) : code
  }

  return (
    <main className="tender">
      <h1>{tender.subject}</h1>
      <dl className="facts">
        <Fact label={t('tender.noticeNumber')}>{tender.notice_number}</Fact>
        <Fact label={t('tender.buyer')}>
          <span className="facts__line">{tender.buyer.name}</span>
          {buyerPlace && <span className="facts__line facts__line--quiet">{buyerPlace}</span>}
        </Fact>
        <Fact label={t('tender.procedureType')}>{procedureTypeName(tender.procedure_type)}</Fact>
        {tender.contract_type && (
          <Fact label={t('tender.contractType')}>{contractTypeName(tender.contract_type)}</Fact>
        )}
        <Fact label={t('tender.cpvCodes')}>{tender.cpv_codes.join(', ')}</Fact>
        <Fact label={t('tender.estimatedValue')}>
          {tender.estimated_value === null
            ? t('tender.estimateNotPublished')
            : format.denars(tender.estimated_value)}
        </Fact>
        <Fact label={t('tender.publishedAt')}>
          <DateTime value={tender.published_at} />
        </Fact>
        <Fact label={t('tender.bidDeadline')}>
          <DateTime value={tender.bid_deadline} />
        </Fact>
      </dl>

      <section className="tender__section" aria-labelledby="tender-lots">
        <h2 id="tender-lots">{t('tender.lots', { total: tender.lots.length })}</h2>
        <ol className="lots">
          {tender.lots.map((lot) => (
            <li key={lot.number} className="lots__lot">
              <span className="lots__number">{t('tender.lot', { number: lot.number })}</span>
              <span>{lot.subject}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="tender__section" aria-labelledby="tender-source">
        <h2 id="tender-source">{t('tender.source')}</h2>
        <p>
          <a href={tender.portal_url} target="_blank" rel="noopener noreferrer">
            {t('tender.portalLink')}
          </a>
        </p>
        <dl className="facts">
          <Fact label={t('tender.snapshotFetched')}>
            <DateTime value={tender.snapshot.fetched_at} />
          </Fact>
          <Fact label={t('tender.snapshotHash')}>
            <code className="hash">{tender.snapshot.content_hash}</code>
          </Fact>
        </dl>
      </section>
    </main>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="facts__fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function DateTime({ value }: { value: string | null }) {
  const { t } = useTranslation()
  const format = useFormat()
  if (value === null) return t('tender.noDate')
  return <time dateTime={value}>{format.dateTime(value)}</time>
}

/** Fetch the Tender. Undefined when the request was abandoned or the visitor sent away. */
async function loadTender(id: string, signal: AbortSignal): Promise<State | undefined> {
  try {
    const response = await fetch(`/api/tenders/${encodeURIComponent(id)}`, { signal })
    if (response.status === 401) {
      // The session ended: back through the gate, then back here.
      const here = window.location.pathname + window.location.search
      window.location.assign(`/gate?next=${encodeURIComponent(here)}`)
      return undefined
    }
    if (response.status === 404) return { status: 'notFound' }
    if (!response.ok) return { status: 'failed' }
    return { status: 'loaded', tender: (await response.json()) as Tender }
  } catch {
    return signal.aborted ? undefined : { status: 'failed' }
  }
}
