import { useTranslation } from 'react-i18next'
import { BuyerLink } from './BuyerLink.tsx'
import { type EvidenceCard, type Source, SourceFacts } from './Evidence.tsx'
import { Day, Fact } from './Facts.tsx'
import { SupplierLink } from './SupplierLink.tsx'
import { TenderLink } from './TenderLink.tsx'

/** The evidence fields of repeated_single_bidder (docs/indicator-catalogue.md, its Evidence
 * table). */
type RepeatedSingleBidderCard = EvidenceCard & {
  buyer_id: string
  buyer_name: string
  supplier_id: string
  supplier_name: string
  is_sole_trader: boolean
  window_start: string
  window_end: string
  contracts_fetched_completely: boolean
  single_offer_tenders: number
  unknown_tenders: number
  competed_tenders: number
  tenders: {
    notice_number: string
    tender_id: string | null
    single_offer_lots: number[]
    contracts: { contract_id: string; day: string; source: Source }[]
  }[]
  unknown_notice_numbers: string[]
}

/** The title of a repeated_single_bidder result: its Buyer–Supplier pair. */
export function RepeatedSingleBidderTitle({
  card,
  indicatorName,
}: { card: EvidenceCard; indicatorName: string }) {
  const { t } = useTranslation()
  const pair = card as RepeatedSingleBidderCard
  return t('repeatedSingleBidder.title', {
    indicator: indicatorName,
    buyer: pair.buyer_name,
    supplier: pair.supplier_name,
  })
}

/** The figures of a repeated_single_bidder result: the pair, the window and its Tender
 * counts, and each single-offer Tender with the Contracts it was read from. */
export function RepeatedSingleBidderFigures({ card }: { card: EvidenceCard }) {
  const { t } = useTranslation()
  const pair = card as RepeatedSingleBidderCard

  return (
    <>
      <p className="note">{t('repeatedSingleBidder.aboutThePair')}</p>
      <dl className="facts">
        <Fact label={t('repeatedSingleBidder.buyer')}>
          <BuyerLink buyer={{ id: pair.buyer_id, name: pair.buyer_name }} />
        </Fact>
        <Fact label={t('repeatedSingleBidder.supplier')}>
          <SupplierLink
            supplier={{
              id: pair.supplier_id,
              name: pair.supplier_name,
              is_sole_trader: pair.is_sole_trader,
              is_foreign: false,
            }}
          />
        </Fact>
        <Fact label={t('repeatedSingleBidder.window')}>
          <Day value={pair.window_start} /> – <Day value={pair.window_end} />
        </Fact>
        <Fact label={t('repeatedSingleBidder.fetchedCompletely')}>
          {pair.contracts_fetched_completely
            ? t('repeatedSingleBidder.windowComplete')
            : t('repeatedSingleBidder.windowIncomplete')}
        </Fact>
        <Fact label={t('repeatedSingleBidder.singleOfferTenders')}>
          {pair.single_offer_tenders}
        </Fact>
        <Fact label={t('repeatedSingleBidder.unknownTenders')}>{pair.unknown_tenders}</Fact>
        <Fact label={t('repeatedSingleBidder.competedTenders')}>{pair.competed_tenders}</Fact>
      </dl>
      {pair.tenders.length > 0 && (
        <>
          <h3>{t('repeatedSingleBidder.tenders', { total: pair.tenders.length })}</h3>
          <ul className="evidence__records">
            {pair.tenders.map((tender) => (
              <li key={tender.notice_number}>
                <dl className="facts">
                  <Fact label={t('contract.noticeNumber')}>
                    {tender.tender_id ? (
                      <TenderLink id={tender.tender_id}>{tender.notice_number}</TenderLink>
                    ) : (
                      tender.notice_number
                    )}
                  </Fact>
                  <Fact label={t('repeatedSingleBidder.singleOfferLots')}>
                    {tender.single_offer_lots.join(', ')}
                  </Fact>
                </dl>
                <ul className="evidence__records">
                  {tender.contracts.map((contract) => (
                    <li key={contract.contract_id}>
                      <dl className="facts">
                        <Fact label={t('repeatedSingleBidder.contractDay')}>
                          <Day value={contract.day} />
                        </Fact>
                      </dl>
                      <SourceFacts
                        source={contract.source}
                        linkText={t('repeatedSingleBidder.contractLink')}
                      />
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </>
      )}
      {pair.unknown_notice_numbers.length > 0 && (
        <dl className="facts">
          <Fact label={t('repeatedSingleBidder.unknownNoticeNumbers')}>
            {pair.unknown_notice_numbers.join(', ')}
          </Fact>
        </dl>
      )}
    </>
  )
}
