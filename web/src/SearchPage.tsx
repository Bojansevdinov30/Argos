import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import { BuyerLink, type BuyerRef } from './BuyerLink.tsx'
import { NotLoaded } from './Facts.tsx'
import { SupplierLink, type SupplierRef } from './SupplierLink.tsx'
import { TenderLink } from './TenderLink.tsx'

const SEPARATOR = ' · ' // Between the facts on one line of a result

/** What the query found of one kind: up to 20 results, and whether more match. */
type Found<T> = { results: T[]; has_more: boolean }

/** What GET /api/search returns. */
type SearchResults = {
  too_short: boolean
  min_length: number
  tenders: Found<{ id: string; notice_number: string; subject: string; buyer: BuyerRef }>
  buyers: Found<BuyerRef & { city: string | null }>
  suppliers: Found<
    SupplierRef & { embs: string | null; matched_alias: string | null; city: string | null }
  >
}

/** The results of a search from the header: Tenders, Buyers and Suppliers, each a link. */
export function SearchPage({ query }: { query: string }) {
  const { t } = useTranslation()
  const state = useApi<SearchResults>(`/api/search?q=${encodeURIComponent(query)}`)

  if (state.status !== 'loaded') {
    return (
      <NotLoaded
        status={state.status}
        texts={{
          loading: t('search.loading'),
          failed: t('search.failed'),
          failedHelp: t('search.failedHelp'),
          // A search is never "not found": any answer but results is a failure.
          notFound: t('search.failed'),
          notFoundHelp: t('search.failedHelp'),
        }}
      />
    )
  }
  const shown = query.trim()
  return (
    <main className="page">
      <h1>{shown ? t('search.resultsFor', { query: shown }) : t('search.title')}</h1>
      <Results found={state.data} query={shown} />
    </main>
  )
}

function Results({ found, query }: { found: SearchResults; query: string }) {
  const { t } = useTranslation()

  if (found.too_short) {
    return (
      <>
        <p>{t('search.tooShort', { min: found.min_length })}</p>
        <p className="note">{t('search.help')}</p>
      </>
    )
  }
  const { tenders, buyers, suppliers } = found
  if (tenders.results.length + buyers.results.length + suppliers.results.length === 0) {
    return (
      <>
        <p>{t('search.nothingFound', { query })}</p>
        <p className="note">{t('search.help')}</p>
      </>
    )
  }
  return (
    <>
      <Group id="search-tenders" heading={t('search.tenders')} found={tenders}>
        {tenders.results.map((tender) => (
          <li key={tender.id} className="card">
            <h3>
              <TenderLink id={tender.id}>{tender.subject}</TenderLink>
            </h3>
            <p className="note">
              {[t('search.noticeNumber', { number: tender.notice_number }), tender.buyer.name].join(
                SEPARATOR,
              )}
            </p>
          </li>
        ))}
      </Group>
      <Group id="search-buyers" heading={t('search.buyers')} found={buyers}>
        {buyers.results.map((buyer) => (
          <li key={buyer.id} className="card">
            <h3>
              <BuyerLink buyer={buyer} />
            </h3>
            {buyer.city && <p className="note">{buyer.city}</p>}
          </li>
        ))}
      </Group>
      <Group id="search-suppliers" heading={t('search.suppliers')} found={suppliers}>
        {suppliers.results.map((supplier) => (
          <li key={supplier.id} className="card">
            <h3>
              <SupplierLink supplier={supplier} />
            </h3>
            <p className="note">
              {[
                supplier.embs ? t('search.embs', { embs: supplier.embs }) : t('search.noEmbs'),
                supplier.city,
              ]
                .filter(Boolean)
                .join(SEPARATOR)}
            </p>
            {supplier.matched_alias && (
              <p className="note">{t('search.alias', { alias: supplier.matched_alias })}</p>
            )}
          </li>
        ))}
      </Group>
    </>
  )
}

/** One kind of result, as a section of its own; nothing when none of the kind was found. */
function Group({
  id,
  heading,
  found,
  children,
}: {
  id: string
  heading: string
  found: Found<unknown>
  children: ReactNode
}) {
  const { t } = useTranslation()
  if (found.results.length === 0) return null
  return (
    <section className="page__section" aria-labelledby={id}>
      <h2 id={id}>{heading}</h2>
      <ol className="cards">{children}</ol>
      {found.has_more && (
        <p className="note">{t('search.more', { shown: found.results.length })}</p>
      )}
    </section>
  )
}
