import { useTranslation } from 'react-i18next'
import { type EvidenceCard, type Source, SourceFacts } from './Evidence.tsx'
import { DateTime, Fact } from './Facts.tsx'
import { useTypeNames } from './typeNames.ts'

/** The evidence fields of single_offer (docs/indicator-catalogue.md, its Evidence table). */
type SingleOfferCard = EvidenceCard & {
  notice_number: string
  lot_number: number
  lot_subject: string
  offer_count: number | null
  tender_id: string | null
  procedure_type: string | null
  offers_are_unit_prices: boolean
  contracts: {
    contract_id: string
    supplier_id: string
    is_framework_agreement: boolean
    number_of_offers: number | null
    published_at: string | null
    source: Source
  }[]
}

/** The title of a single_offer result: its Lot's number and the indicator's name. */
export function SingleOfferTitle({
  card,
  indicatorName,
}: { card: EvidenceCard; indicatorName: string }) {
  const { t } = useTranslation()
  const lot = card as SingleOfferCard
  return t('singleOffer.title', { number: lot.lot_number, indicator: indicatorName })
}

/** The figures of a single_offer result: its Lot, and the Contract records it was read from. */
export function SingleOfferFigures({ card }: { card: EvidenceCard }) {
  const { t } = useTranslation()
  const names = useTypeNames()
  const lot = card as SingleOfferCard
  return (
    <>
      <dl className="facts">
        <Fact label={t('singleOffer.lotSubject')}>{lot.lot_subject}</Fact>
        <Fact label={t('singleOffer.offerCount')}>{lot.offer_count ?? t('common.notKnown')}</Fact>
        {lot.procedure_type && (
          <Fact label={t('singleOffer.procedureType')}>
            {names.procedureType(lot.procedure_type)}
          </Fact>
        )}
      </dl>
      {lot.offers_are_unit_prices && <p className="note">{t('singleOffer.unitPrices')}</p>}
      {lot.contracts.length > 0 && (
        <>
          <h3>{t('singleOffer.contractRecords', { total: lot.contracts.length })}</h3>
          <ul className="evidence__records">
            {lot.contracts.map((record) => (
              <li key={record.contract_id}>
                <dl className="facts">
                  <Fact label={t('singleOffer.offerCount')}>
                    {record.number_of_offers ?? t('common.notKnown')}
                  </Fact>
                  <Fact label={t('singleOffer.publishedAt')}>
                    <DateTime value={record.published_at} />
                  </Fact>
                </dl>
                {record.is_framework_agreement && (
                  <p className="note">{t('contract.frameworkAgreement')}</p>
                )}
                <SourceFacts source={record.source} linkText={t('singleOffer.contractLink')} />
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}
