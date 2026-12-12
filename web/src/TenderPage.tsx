import { useTranslation } from 'react-i18next'
import {
  type Annex,
  Annexes,
  type Duration,
  DurationText,
  type Realization,
  RealizationFacts,
} from './AfterSigning.tsx'
import { useApi } from './api.ts'
import { type Cancellation, type Cancelled, Cancellations } from './Cancellations.tsx'
import { DateTime, Day, Fact, NotLoaded } from './Facts.tsx'
import { useFormat } from './format.ts'
import { type SupplierRef, SupplierLink } from './SupplierLink.tsx'

type Offer = { supplier: SupplierRef; price: number; source: string }

type Award = {
  lot_number: number
  subject: string
  contract_id: string
  supplier: SupplierRef
  number_of_offers: number | null
  highest_offer: number | null
  lowest_offer: number | null
  offers_are_unit_prices: boolean
  offers: Offer[]
}

type Contract = {
  id: string
  contract_number: string | null
  supplier: SupplierRef
  group_members: SupplierRef[]
  subcontractors: SupplierRef[]
  lot_numbers: number[]
  value_with_vat: number | null
  value_without_vat: number | null
  signed_on: string | null
  published_at: string | null
  is_framework_agreement: boolean
  duration: Duration | null
  annexes: Annex[]
  realization: Realization | null
  portal_url: string
}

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
  cancelled: Cancelled
  cancellations: Cancellation[]
  portal_url: string
  snapshot: { fetched_at: string; content_hash: string; entry_hash: string }
  bidders: SupplierRef[]
  bidders_exact_per_lot: boolean | null
  awards: Award[]
  contracts: Contract[]
}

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
// How an Offer's price is known, as the API words it.
const OFFER_SOURCES = ['only_offer', 'equal_offers', 'contract_value', 'other_of_two'] as const

/** One Tender: whether it was cancelled, its facts, its Lots, its Bidders, Awards and
 * Contracts, and its source. */
export function TenderPage({ id }: { id: string }) {
  const { t } = useTranslation()
  const state = useApi<Tender>(`/api/tenders/${encodeURIComponent(id)}`)

  if (state.status !== 'loaded') {
    return (
      <NotLoaded
        status={state.status}
        texts={{
          loading: t('tender.loading'),
          notFound: t('tender.notFound'),
          notFoundHelp: t('tender.notFoundHelp'),
          failed: t('tender.failed'),
          failedHelp: t('tender.failedHelp'),
        }}
      />
    )
  }
  return <TenderDetail tender={state.data} />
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
    <main className="page">
      <h1>{tender.subject}</h1>
      <Cancellations cancelled={tender.cancelled} cancellations={tender.cancellations} />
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

      <section className="page__section" aria-labelledby="tender-lots">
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

      {tender.contracts.length === 0 ? (
        <section className="page__section" aria-labelledby="tender-contracts">
          <h2 id="tender-contracts">{t('tender.contracts', { total: 0 })}</h2>
          <p>{t('tender.noContracts')}</p>
        </section>
      ) : (
        <>
          <Bidders bidders={tender.bidders} exactPerLot={tender.bidders_exact_per_lot ?? false} />
          <Awards awards={tender.awards} />
          <Contracts contracts={tender.contracts} />
        </>
      )}

      <section className="page__section" aria-labelledby="tender-source">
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

function Bidders({ bidders, exactPerLot }: { bidders: SupplierRef[]; exactPerLot: boolean }) {
  const { t } = useTranslation()
  return (
    <section className="page__section" aria-labelledby="tender-bidders">
      <h2 id="tender-bidders">{t('tender.bidders', { total: bidders.length })}</h2>
      {!exactPerLot && <p className="note">{t('tender.biddersNotPerLot')}</p>}
      <ul className="parties">
        {bidders.map((bidder) => (
          <li key={bidder.id}>
            <SupplierLink supplier={bidder} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Awards({ awards }: { awards: Award[] }) {
  const { t } = useTranslation()
  return (
    <section className="page__section" aria-labelledby="tender-awards">
      <h2 id="tender-awards">{t('tender.awards', { total: awards.length })}</h2>
      <ol className="cards">
        {awards.map((award) => (
          <li key={`${award.contract_id}-${award.lot_number}`} className="card">
            <AwardDetail award={award} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function AwardDetail({ award }: { award: Award }) {
  const { t } = useTranslation()
  const format = useFormat()

  // Unit prices are no amounts in denars: they are shown as bare figures.
  function offerFigure(value: number | null): string {
    if (value === null) return t('common.notKnown')
    return award.offers_are_unit_prices ? format.amount(value) : format.denars(value)
  }

  function sourceName(source: string): string {
    const known = OFFER_SOURCES.find((name) => name === source)
    return known ? t(`offerSource.${known}`) : source
  }

  return (
    <>
      <h3>{t('tender.awardTitle', { number: award.lot_number, subject: award.subject })}</h3>
      <dl className="facts">
        <Fact label={t('tender.supplier')}>
          <SupplierLink supplier={award.supplier} />
        </Fact>
        <Fact label={t('tender.numberOfOffers')}>
          {award.number_of_offers ?? t('common.notKnown')}
        </Fact>
        <Fact label={t('tender.highestOffer')}>{offerFigure(award.highest_offer)}</Fact>
        <Fact label={t('tender.lowestOffer')}>{offerFigure(award.lowest_offer)}</Fact>
      </dl>
      {award.offers_are_unit_prices ? (
        <p className="note">{t('tender.unitPrices')}</p>
      ) : award.offers.length === 0 ? (
        <p className="note">{t('tender.noKnownOffers')}</p>
      ) : (
        <>
          <h4>{t('tender.knownOffers')}</h4>
          <ul className="offers">
            {award.offers.map((offer) => (
              <li key={offer.supplier.id} className="offers__offer">
                <SupplierLink supplier={offer.supplier} />
                <span className="offers__figures">
                  <span className="offers__price">{format.denars(offer.price)}</span>
                  <span className="note">{sourceName(offer.source)}</span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

function Contracts({ contracts }: { contracts: Contract[] }) {
  const { t } = useTranslation()
  return (
    <section className="page__section" aria-labelledby="tender-contracts">
      <h2 id="tender-contracts">{t('tender.contracts', { total: contracts.length })}</h2>
      <ol className="cards">
        {contracts.map((contract) => (
          <li key={contract.id} className="card">
            <ContractDetail contract={contract} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function ContractDetail({ contract }: { contract: Contract }) {
  const { t } = useTranslation()
  const format = useFormat()
  return (
    <>
      <h3>
        {contract.contract_number
          ? t('contract.title', { number: contract.contract_number })
          : t('contract.withoutNumber')}
      </h3>
      <dl className="facts">
        <Fact label={t('contract.supplier')}>
          <SupplierLink supplier={contract.supplier} />
        </Fact>
        {contract.group_members.length > 0 && (
          <Fact label={t('contract.groupMembers')}>
            <PartyList parties={contract.group_members} />
          </Fact>
        )}
        {contract.subcontractors.length > 0 && (
          <Fact label={t('contract.subcontractors')}>
            <PartyList parties={contract.subcontractors} />
          </Fact>
        )}
        <Fact label={t('contract.lots')}>{contract.lot_numbers.join(', ')}</Fact>
        <Fact label={t('contract.valueWithoutVat')}>
          {format.knownDenars(contract.value_without_vat)}
        </Fact>
        <Fact label={t('contract.valueWithVat')}>
          {format.knownDenars(contract.value_with_vat)}
        </Fact>
        <Fact label={t('contract.signedOn')}>
          <Day value={contract.signed_on} />
        </Fact>
        {contract.duration && (
          <Fact label={t('contract.duration')}>
            <DurationText duration={contract.duration} />
          </Fact>
        )}
        <Fact label={t('contract.publishedAt')}>
          <DateTime value={contract.published_at} />
        </Fact>
      </dl>
      {contract.is_framework_agreement && (
        <p className="note">{t('contract.frameworkAgreement')}</p>
      )}
      <p>
        <a href={contract.portal_url} target="_blank" rel="noopener noreferrer">
          {t('contract.portalLink')}
        </a>
      </p>
      <Annexes annexes={contract.annexes} />
      <RealizationFacts realization={contract.realization} />
    </>
  )
}

function PartyList({ parties }: { parties: SupplierRef[] }) {
  return (
    <ul className="parties">
      {parties.map((party) => (
        <li key={party.id}>
          <SupplierLink supplier={party} />
        </li>
      ))}
    </ul>
  )
}
