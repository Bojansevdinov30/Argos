import { useTranslation } from 'react-i18next'
import { DateTime, Fact } from './Facts.tsx'

/** A cancellation of a Tender, or of some of its Lots, as GET /api/tenders/{id} returns it. */
export type Cancellation = {
  id: string
  published_at: string | null
  reason_code: number | null
  reason: string | null
  explanation: string | null
  cancels_some_lots: boolean
  portal_url: string
}

/** Whether a Tender is cancelled, as the API says: as a whole, or in some of its Lots. */
export type Cancelled = 'whole' | 'some_lots' | null

/** That the Tender was cancelled, wholly or in some Lots, and why. Nothing if it wasn't. */
export function Cancellations({
  cancelled,
  cancellations,
}: {
  cancelled: Cancelled
  cancellations: Cancellation[]
}) {
  const { t } = useTranslation()
  if (cancelled === null) return null

  return (
    <section className="page__section cancellations" aria-labelledby="tender-cancellations">
      <h2 id="tender-cancellations">
        {cancelled === 'whole' ? t('cancellation.wholeTender') : t('cancellation.someLots')}
      </h2>
      <ol className="cards">
        {cancellations.map((cancellation) => (
          <li key={cancellation.id} className="card cancellations__cancellation">
            <CancellationDetail cancellation={cancellation} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function CancellationDetail({ cancellation }: { cancellation: Cancellation }) {
  const { t } = useTranslation()
  return (
    <>
      <dl className="facts">
        <Fact label={t('cancellation.publishedAt')}>
          <DateTime value={cancellation.published_at} />
        </Fact>
        <Fact label={t('cancellation.reason')}>
          <span className="facts__line">{cancellation.reason ?? t('common.notKnown')}</span>
          {cancellation.reason_code !== null && (
            <span className="facts__line facts__line--quiet">
              {t('cancellation.reasonCode', { code: cancellation.reason_code })}
            </span>
          )}
        </Fact>
        {cancellation.explanation && (
          <Fact label={t('cancellation.explanation')}>{cancellation.explanation}</Fact>
        )}
      </dl>
      {cancellation.cancels_some_lots && <p className="note">{t('cancellation.whichLots')}</p>}
      <p>
        <a href={cancellation.portal_url} target="_blank" rel="noopener noreferrer">
          {t('cancellation.portalLink')}
        </a>
      </p>
    </>
  )
}
