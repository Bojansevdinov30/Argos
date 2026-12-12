import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import { BuyerLink } from './BuyerLink.tsx'
import { DateTime, Day, Fact, NotLoaded } from './Facts.tsx'
import { useFormat } from './format.ts'
import { SupplierMarks } from './SupplierLink.tsx'

/** The Awards of one Contract the Supplier signed: the Lots, and the Contract itself. */
type AwardedContract = {
  contract_id: string
  notice_number: string
  tender_id: string | null
  subject: string
  buyer: { id: string; name: string }
  lots: { number: number; subject: string }[]
  signed_on: string | null
  published_at: string | null
  value_with_vat: number | null
  value_without_vat: number | null
  is_framework_agreement: boolean
  portal_url: string
}

/** A Supplier or Bidder as GET /api/suppliers/{id} returns it. */
type Supplier = {
  id: string
  embs: string | null
  name: string
  aliases: string[]
  edb: string | null
  address: string | null
  city: string | null
  is_sole_trader: boolean
  is_foreign: boolean
  first_seen: string | null
  awards: AwardedContract[]
}

/** One Supplier or Bidder: its ЕМБС, its names, and the Awards it won. */
export function SupplierPage({ id }: { id: string }) {
  const { t } = useTranslation()
  const state = useApi<Supplier>(`/api/suppliers/${encodeURIComponent(id)}`)

  if (state.status !== 'loaded') {
    return (
      <NotLoaded
        status={state.status}
        texts={{
          loading: t('supplier.loading'),
          notFound: t('supplier.notFound'),
          notFoundHelp: t('supplier.notFoundHelp'),
          failed: t('supplier.failed'),
          failedHelp: t('supplier.failedHelp'),
        }}
      />
    )
  }
  return <SupplierDetail supplier={state.data} />
}

function SupplierDetail({ supplier }: { supplier: Supplier }) {
  const { t } = useTranslation()
  const place = [supplier.address, supplier.city].filter(Boolean).join(', ')

  return (
    <main className="page">
      <h1>{supplier.name}</h1>
      {(supplier.is_sole_trader || supplier.is_foreign) && (
        <p className="marks">
          <SupplierMarks isSoleTrader={supplier.is_sole_trader} isForeign={supplier.is_foreign} />
        </p>
      )}
      <dl className="facts">
        <Fact label={t('supplier.embs')}>{supplier.embs ?? t('supplier.noEmbs')}</Fact>
        <Fact label={t('supplier.edb')}>{supplier.edb ?? t('common.notKnown')}</Fact>
        <Fact label={t('supplier.address')}>{place || t('common.notKnown')}</Fact>
        <Fact label={t('supplier.firstSeen')}>
          <Day value={supplier.first_seen} />
        </Fact>
      </dl>

      <section className="page__section" aria-labelledby="supplier-aliases">
        <h2 id="supplier-aliases">{t('supplier.aliases')}</h2>
        {supplier.aliases.length === 0 ? (
          <p>{t('supplier.noAliases')}</p>
        ) : (
          <ul className="parties">
            {supplier.aliases.map((alias) => (
              <li key={alias}>{alias}</li>
            ))}
          </ul>
        )}
      </section>

      <section className="page__section" aria-labelledby="supplier-awards">
        <h2 id="supplier-awards">{t('supplier.awards', { total: supplier.awards.length })}</h2>
        {supplier.awards.length === 0 ? (
          <p>{t('supplier.noAwards')}</p>
        ) : (
          <ol className="cards">
            {supplier.awards.map((award) => (
              <li key={award.contract_id} className="card">
                <Award award={award} />
              </li>
            ))}
          </ol>
        )}
      </section>
    </main>
  )
}

function Award({ award }: { award: AwardedContract }) {
  const { t } = useTranslation()
  const format = useFormat()
  return (
    <>
      <h3>
        {award.tender_id ? (
          <a href={`/tenders/${encodeURIComponent(award.tender_id)}`}>{award.subject}</a>
        ) : (
          award.subject
        )}
      </h3>
      <dl className="facts">
        <Fact label={t('contract.noticeNumber')}>{award.notice_number}</Fact>
        <Fact label={t('contract.buyer')}>
          <BuyerLink buyer={award.buyer} />
        </Fact>
        <Fact label={t('contract.lots')}>
          <ul className="parties">
            {award.lots.map((lot) => (
              <li key={lot.number}>
                {t('contract.lot', { number: lot.number, subject: lot.subject })}
              </li>
            ))}
          </ul>
        </Fact>
        <Fact label={t('contract.valueWithoutVat')}>
          {award.value_without_vat === null
            ? t('common.notKnown')
            : format.denars(award.value_without_vat)}
        </Fact>
        <Fact label={t('contract.signedOn')}>
          <Day value={award.signed_on} />
        </Fact>
        <Fact label={t('contract.publishedAt')}>
          <DateTime value={award.published_at} />
        </Fact>
      </dl>
      {award.is_framework_agreement && <p className="note">{t('contract.frameworkAgreement')}</p>}
      <p>
        <a href={award.portal_url} target="_blank" rel="noopener noreferrer">
          {t('contract.portalLink')}
        </a>
      </p>
    </>
  )
}
