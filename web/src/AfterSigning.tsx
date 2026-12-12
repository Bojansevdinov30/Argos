import { useTranslation } from 'react-i18next'
import { DateTime, Fact } from './Facts.tsx'
import { useFormat } from './format.ts'

/** How long a Contract runs, in whichever of these terms the record gives. */
export type Duration = {
  months: number | null
  days: number | null
  starts_on: string | null
  ends_on: string | null
}

/** A change to a signed Contract, as GET /api/tenders/{id} returns it. */
export type Annex = {
  id: string
  published_at: string | null
  old_value_with_vat: number | null
  new_value_with_vat: number | null
  value_increase_percent: number | null
  changes_duration: boolean
  duration: Duration | null
  duration_change: { months: number | null; days: number | null } | null
  legal_grounds: { code: number; text: string }[]
  reason: string | null
  portal_url: string
}

/** The Buyer's latest report of how far a Contract was realized and paid. */
export type Realization = {
  extent: string | null
  contract_value_with_vat: number | null
  realized_value_with_vat: number | null
  paid_value_with_vat: number | null
  published_at: string | null
  portal_url: string
}

// How far a Contract was realized, as the API words it.
const EXTENTS = ['full', 'partial', 'not_realized'] as const

/** A duration: its months and days, and the days it runs from and to, where given. */
export function DurationText({ duration }: { duration: Duration }) {
  const { t } = useTranslation()
  const format = useFormat()
  const terms = [
    duration.months === null ? null : t('duration.months', { value: duration.months }),
    duration.days === null ? null : t('duration.days', { value: duration.days }),
  ].filter((term) => term !== null)
  const start = duration.starts_on && format.date(duration.starts_on)
  const end = duration.ends_on && format.date(duration.ends_on)

  return (
    <>
      {terms.length > 0 && <span className="facts__line">{terms.join(', ')}</span>}
      {start && end && <span className="facts__line">{t('duration.period', { start, end })}</span>}
      {start && !end && <span className="facts__line">{t('duration.from', { start })}</span>}
      {end && !start && <span className="facts__line">{t('duration.until', { end })}</span>}
    </>
  )
}

/** A Contract's Annexes, oldest first. */
export function Annexes({ annexes }: { annexes: Annex[] }) {
  const { t } = useTranslation()
  return (
    <>
      <h4>{t('annex.heading', { total: annexes.length })}</h4>
      {annexes.length === 0 ? (
        <p className="note">{t('annex.none')}</p>
      ) : (
        <ol className="annexes">
          {annexes.map((annex) => (
            <li key={annex.id} className="annexes__annex">
              <AnnexDetail annex={annex} />
            </li>
          ))}
        </ol>
      )}
    </>
  )
}

function AnnexDetail({ annex }: { annex: Annex }) {
  const { t } = useTranslation()
  const format = useFormat()
  // Only an Annex that says it changes the duration has a change to show.
  const change = annex.changes_duration ? annex.duration_change : null

  return (
    <>
      <h5>
        {annex.published_at
          ? t('annex.title', { published: format.dateTime(annex.published_at) })
          : t('annex.withoutDate')}
      </h5>
      <dl className="facts">
        <Fact label={t('annex.oldValue')}>{format.knownDenars(annex.old_value_with_vat)}</Fact>
        <Fact label={t('annex.newValue')}>{format.knownDenars(annex.new_value_with_vat)}</Fact>
        {annex.value_increase_percent !== null && (
          <Fact label={t('annex.valueIncrease')}>
            {format.percent(annex.value_increase_percent)}
          </Fact>
        )}
        {annex.changes_duration && annex.duration && (
          <Fact label={t('annex.duration')}>
            <DurationText duration={annex.duration} />
          </Fact>
        )}
        {change && (
          <Fact label={t('annex.durationChange')}>
            {change.months !== null
              ? t('duration.months', { value: format.signed(change.months) })
              : t('duration.days', { value: format.signed(change.days ?? 0) })}
          </Fact>
        )}
        {annex.legal_grounds.length > 0 && (
          <Fact label={t('annex.legalGround')}>
            {annex.legal_grounds.map((ground) => (
              <span key={ground.code} className="facts__line">
                {ground.text}
              </span>
            ))}
          </Fact>
        )}
        {annex.reason && <Fact label={t('annex.reason')}>{annex.reason}</Fact>}
      </dl>
      <p>
        <a href={annex.portal_url} target="_blank" rel="noopener noreferrer">
          {t('annex.portalLink')}
        </a>
      </p>
    </>
  )
}

/** How far a Contract was realized and paid, as its Buyer last reported. */
export function RealizationFacts({ realization }: { realization: Realization | null }) {
  const { t } = useTranslation()
  const format = useFormat()

  function extentName(extent: string | null): string {
    const known = EXTENTS.find((name) => name === extent)
    return known ? t(`realization.extents.${known}`) : t('common.notKnown')
  }

  return (
    <>
      <h4>{t('realization.heading')}</h4>
      {realization === null ? (
        <p className="note">{t('realization.none')}</p>
      ) : (
        <dl className="facts">
          <Fact label={t('realization.extent')}>{extentName(realization.extent)}</Fact>
          <Fact label={t('realization.realizedValue')}>
            {format.knownDenars(realization.realized_value_with_vat)}
          </Fact>
          <Fact label={t('realization.paidValue')}>
            {format.knownDenars(realization.paid_value_with_vat)}
          </Fact>
          <Fact label={t('realization.contractValue')}>
            {format.knownDenars(realization.contract_value_with_vat)}
          </Fact>
          <Fact label={t('realization.publishedAt')}>
            <DateTime value={realization.published_at} />
          </Fact>
        </dl>
      )}
      {realization && (
        <p>
          <a href={realization.portal_url} target="_blank" rel="noopener noreferrer">
            {t('realization.portalLink')}
          </a>
        </p>
      )}
    </>
  )
}
