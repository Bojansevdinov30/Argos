import { useTranslation } from 'react-i18next'
import { type EvidenceCard, type Source, SourceFacts } from './Evidence.tsx'
import { DateTime, Day, Fact } from './Facts.tsx'
import { useFormat } from './format.ts'

/** The evidence fields of large_annex_increase (docs/indicator-catalogue.md, its Evidence
 * table). The Annexes' free-text reason is never among them: it could name a person. */
type LargeAnnexIncreaseCard = EvidenceCard & {
  contract_id: string
  contract_label: string
  notice_number: string
  tender_id: string | null
  is_framework_agreement: boolean
  contract_value_with_vat: number | null
  value_before: number | null
  value_now: number | null
  increase_percent: number | null
  largest_single_increase_percent: number | null
  annex_count: number
  annexes: {
    annex_id: string
    published_at: string | null
    old_value_with_vat: number | null
    new_value_with_vat: number | null
    value_increase_percent: number | null
    legal_grounds: string[]
    source: Source
  }[]
  annexes_fetched_through: string | null
}

/** The title of a large_annex_increase result: its Contract and the indicator's name. */
export function LargeAnnexIncreaseTitle({
  card,
  indicatorName,
}: { card: EvidenceCard; indicatorName: string }) {
  const { t } = useTranslation()
  const contract = card as LargeAnnexIncreaseCard
  return t('largeAnnexIncrease.title', { label: contract.contract_label, indicator: indicatorName })
}

/** The figures of a large_annex_increase result: the Contract's value before and after its
 * Annexes, and each Annex with the page it was read from. */
export function LargeAnnexIncreaseFigures({ card }: { card: EvidenceCard }) {
  const { t } = useTranslation()
  const format = useFormat()
  const contract = card as LargeAnnexIncreaseCard
  const percent = (value: number | null) =>
    value === null ? t('common.notKnown') : format.percent(value)

  return (
    <>
      <dl className="facts">
        <Fact label={t('largeAnnexIncrease.contractValue')}>
          {format.knownDenars(contract.contract_value_with_vat)}
        </Fact>
        <Fact label={t('largeAnnexIncrease.valueBefore')}>
          {format.knownDenars(contract.value_before)}
        </Fact>
        <Fact label={t('largeAnnexIncrease.valueNow')}>
          {format.knownDenars(contract.value_now)}
        </Fact>
        <Fact label={t('largeAnnexIncrease.increase')}>{percent(contract.increase_percent)}</Fact>
        <Fact label={t('largeAnnexIncrease.largestSingleIncrease')}>
          {percent(contract.largest_single_increase_percent)}
        </Fact>
        <Fact label={t('largeAnnexIncrease.fetchedThrough')}>
          <Day value={contract.annexes_fetched_through} />
        </Fact>
      </dl>
      {contract.is_framework_agreement && (
        <p className="note">{t('contract.frameworkAgreement')}</p>
      )}
      <h3>{t('largeAnnexIncrease.annexes', { total: contract.annex_count })}</h3>
      {contract.annexes.length === 0 ? (
        <p>{t('largeAnnexIncrease.noAnnexes')}</p>
      ) : (
        <ul className="evidence__records">
          {contract.annexes.map((annex) => (
            <li key={annex.annex_id}>
              <dl className="facts">
                <Fact label={t('largeAnnexIncrease.publishedAt')}>
                  <DateTime value={annex.published_at} />
                </Fact>
                <Fact label={t('largeAnnexIncrease.oldValue')}>
                  {format.knownDenars(annex.old_value_with_vat)}
                </Fact>
                <Fact label={t('largeAnnexIncrease.newValue')}>
                  {format.knownDenars(annex.new_value_with_vat)}
                </Fact>
                <Fact label={t('largeAnnexIncrease.annexIncrease')}>
                  {percent(annex.value_increase_percent)}
                </Fact>
                {annex.legal_grounds.length > 0 && (
                  <Fact label={t('largeAnnexIncrease.legalGrounds')}>
                    <ul className="parties">
                      {annex.legal_grounds.map((ground) => (
                        <li key={ground}>{ground}</li>
                      ))}
                    </ul>
                  </Fact>
                )}
              </dl>
              <SourceFacts source={annex.source} linkText={t('largeAnnexIncrease.annexLink')} />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
