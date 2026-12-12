import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import type { EvidenceCard } from './Evidence.tsx'
import { Day, Fact, NotLoaded } from './Facts.tsx'
import { useFormat } from './format.ts'
import { IndicatorResults, type RiskScores, RiskScoresSection } from './Risk.tsx'
import { type SupplierRef, SupplierLink } from './SupplierLink.tsx'
import { useTypeNames } from './typeNames.ts'

/** How many, and their value with VAT in denars. */
type Totals = { count: number; value_with_vat: number }

type Period = { from: string; to: string }

type ProcedureTypeShare = { procedure_type: string | null; tenders: number; contracts: Totals }

type TopSupplier = {
  supplier: SupplierRef
  value_with_vat: number
  contracts: number
  call_offs: number // Contracts concluded under framework agreements
  direct_purchases: number
}

type YearOfDirectPurchases = Totals & {
  year: number
  contract_types: (Totals & { contract_type: string | null })[]
  service_categories: (Totals & { service_category: string })[]
}

/** A Buyer as GET /api/buyers/{id} returns it. */
type Buyer = {
  id: string
  name: string
  address: string | null
  city: string | null
  category: string | null
  period: Period
  spending: {
    value_with_vat: number
    contracts: Totals
    call_offs: Totals // Contracts concluded under framework agreements
    direct_purchases: Totals
    framework_agreements: Totals
  }
  procedure_types: ProcedureTypeShare[]
  top_suppliers: TopSupplier[]
  direct_purchases_by_year: YearOfDirectPurchases[]
  risk_scores: RiskScores // Whatever the period
  indicator_results: EvidenceCard[] // About its Buyer–Supplier pairs
}

/** One Buyer: its spending in a period, its Procedure Type mix and top Suppliers in that
 * period, and its Direct Purchases per year. The period comes from the address's `from`
 * and `to`; without them, the API's default: the last 12 months. */
export function BuyerPage({ id, search }: { id: string; search: string }) {
  const { t } = useTranslation()
  const state = useApi<Buyer>(`/api/buyers/${encodeURIComponent(id)}${periodQuery(search)}`)

  if (state.status !== 'loaded') {
    return (
      <NotLoaded
        status={state.status}
        texts={{
          loading: t('buyer.loading'),
          notFound: t('buyer.notFound'),
          notFoundHelp: t('buyer.notFoundHelp'),
          failed: t('buyer.failed'),
          failedHelp: t('buyer.failedHelp'),
        }}
      />
    )
  }
  return <BuyerDetail buyer={state.data} />
}

/** The period the address asks for, as the API's query string: `from` and `to`, where given. */
function periodQuery(search: string): string {
  const asked = new URLSearchParams(search)
  const query = new URLSearchParams()
  for (const name of ['from', 'to']) {
    const value = asked.get(name)
    if (value) query.set(name, value)
  }
  const text = query.toString()
  return text ? `?${text}` : ''
}

function BuyerDetail({ buyer }: { buyer: Buyer }) {
  const { t } = useTranslation()
  const place = [buyer.address, buyer.city].filter(Boolean).join(', ')

  return (
    <main className="page">
      <h1>{buyer.name}</h1>
      <dl className="facts">
        <Fact label={t('buyer.address')}>{place || t('common.notKnown')}</Fact>
        <Fact label={t('buyer.category')}>{buyer.category ?? t('common.notKnown')}</Fact>
      </dl>
      <RiskScoresSection scores={buyer.risk_scores} />
      <IndicatorResults results={buyer.indicator_results} empty={t('buyer.noRiskResults')} />
      <PeriodForm period={buyer.period} />
      <Spending spending={buyer.spending} />
      <ProcedureTypes shares={buyer.procedure_types} />
      <TopSuppliers suppliers={buyer.top_suppliers} />
      <DirectPurchasesByYear years={buyer.direct_purchases_by_year} />
    </main>
  )
}

/** The period the figures are for, and a form to choose another: it reloads the page
 * with the chosen days in the address. */
function PeriodForm({ period }: { period: Period }) {
  const { t } = useTranslation()
  const [from, setFrom] = useState(period.from)
  const [to, setTo] = useState(period.to)

  return (
    <section className="page__section" aria-labelledby="buyer-period">
      <h2 id="buyer-period">{t('buyer.period')}</h2>
      <p>
        {t('buyer.periodShown')} <Day value={period.from} /> – <Day value={period.to} />
      </p>
      <form className="inline-form" method="get">
        <label className="inline-form__field">
          <span>{t('buyer.periodFrom')}</span>
          <input
            type="date"
            name="from"
            value={from}
            max={to}
            required
            onChange={(event) => setFrom(event.target.value)}
          />
        </label>
        <label className="inline-form__field">
          <span>{t('buyer.periodTo')}</span>
          <input
            type="date"
            name="to"
            value={to}
            min={from}
            required
            onChange={(event) => setTo(event.target.value)}
          />
        </label>
        <button type="submit">{t('buyer.periodShow')}</button>
      </form>
    </section>
  )
}

function Spending({ spending }: { spending: Buyer['spending'] }) {
  const { t } = useTranslation()
  const format = useFormat()

  return (
    <section className="page__section" aria-labelledby="buyer-spending">
      <h2 id="buyer-spending">{t('buyer.spending')}</h2>
      <p className="note">{t('buyer.spendingMeans')}</p>
      <dl className="facts">
        <Fact label={t('buyer.spendingTotal')}>{format.denars(spending.value_with_vat)}</Fact>
        <Fact label={t('buyer.contractsSigned')}>
          <CountAndValue totals={spending.contracts} />
        </Fact>
        <Fact label={t('buyer.callOffs')}>
          <CountAndValue totals={spending.call_offs} />
        </Fact>
        <Fact label={t('buyer.directPurchasesMade')}>
          <CountAndValue totals={spending.direct_purchases} />
        </Fact>
        <Fact label={t('buyer.frameworkAgreementsSigned')}>
          <CountAndValue totals={spending.framework_agreements} />
        </Fact>
      </dl>
      <p className="note">{t('buyer.figuresAre')}</p>
    </section>
  )
}

function ProcedureTypes({ shares }: { shares: ProcedureTypeShare[] }) {
  const { t } = useTranslation()
  const names = useTypeNames()

  return (
    <section className="page__section" aria-labelledby="buyer-procedure-types">
      <h2 id="buyer-procedure-types">{t('buyer.procedureTypes')}</h2>
      <p className="note">{t('buyer.procedureTypesCount')}</p>
      {shares.length === 0 ? (
        <p>{t('buyer.noProcedureTypes')}</p>
      ) : (
        <ol className="cards">
          {shares.map((share) => (
            <li key={share.procedure_type ?? ''} className="card">
              <h3>
                {share.procedure_type === null
                  ? t('buyer.procedureTypeNotKnown')
                  : names.procedureType(share.procedure_type)}
              </h3>
              <dl className="facts">
                <Fact label={t('buyer.tendersPublished')}>{share.tenders}</Fact>
                <Fact label={t('buyer.contractsSigned')}>
                  <CountAndValue totals={share.contracts} />
                </Fact>
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function TopSuppliers({ suppliers }: { suppliers: TopSupplier[] }) {
  const { t } = useTranslation()
  const format = useFormat()

  return (
    <section className="page__section" aria-labelledby="buyer-top-suppliers">
      <h2 id="buyer-top-suppliers">{t('buyer.topSuppliers')}</h2>
      {suppliers.length === 0 ? (
        <p>{t('buyer.noTopSuppliers')}</p>
      ) : (
        <ol className="cards">
          {suppliers.map((top) => (
            <li key={top.supplier.id} className="card">
              <h3>
                <SupplierLink supplier={top.supplier} />
              </h3>
              <dl className="facts">
                <Fact label={t('buyer.supplierSpending')}>{format.denars(top.value_with_vat)}</Fact>
                <Fact label={t('buyer.supplierContracts')}>{top.contracts}</Fact>
                <Fact label={t('buyer.supplierCallOffs')}>{top.call_offs}</Fact>
                <Fact label={t('buyer.supplierDirectPurchases')}>{top.direct_purchases}</Fact>
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function DirectPurchasesByYear({ years }: { years: YearOfDirectPurchases[] }) {
  const { t } = useTranslation()
  const names = useTypeNames()

  return (
    <section className="page__section" aria-labelledby="buyer-direct-purchases">
      <h2 id="buyer-direct-purchases">{t('buyer.directPurchasesByYear')}</h2>
      <p className="note">{t('buyer.directPurchasesEveryYear')}</p>
      {years.length === 0 ? (
        <p>{t('buyer.noDirectPurchases')}</p>
      ) : (
        <ol className="cards">
          {years.map((year) => (
            <li key={year.year} className="card">
              <h3>{year.year}</h3>
              <dl className="facts">
                <Fact label={t('buyer.directPurchasesMade')}>
                  <CountAndValue totals={year} />
                </Fact>
                {year.contract_types.map((totals) => (
                  <Fact
                    key={totals.contract_type ?? ''}
                    label={
                      totals.contract_type === null
                        ? t('buyer.contractTypeNotKnown')
                        : names.contractType(totals.contract_type)
                    }
                  >
                    <CountAndValue totals={totals} />
                  </Fact>
                ))}
              </dl>
              {year.service_categories.length > 0 && (
                <>
                  <h4>{t('buyer.serviceCategories')}</h4>
                  <dl className="facts">
                    {year.service_categories.map((totals) => (
                      <Fact key={totals.service_category} label={totals.service_category}>
                        <CountAndValue totals={totals} />
                      </Fact>
                    ))}
                  </dl>
                </>
              )}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

/** How many, and what they are worth with VAT, e.g. "4, worth MKD 63,436.00". */
function CountAndValue({ totals }: { totals: Totals }) {
  const { t } = useTranslation()
  const format = useFormat()
  return t('buyer.countAndValue', {
    number: totals.count,
    value: format.denars(totals.value_with_vat),
  })
}
