import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import { BuyerLink, type BuyerRef } from './BuyerLink.tsx'
import type { Texts } from './Evidence.tsx'
import { Fact } from './Facts.tsx'
import { GeneratedBadge } from './GeneratedEvidence.tsx'
import { useInLanguage } from './inLanguage.ts'
import {
  BuyerSummary,
  type ListedBuyer,
  type ListedSupplier,
  SEPARATOR,
  SupplierSummary,
} from './ListRows.tsx'
import { type RiskScores, ScoreText } from './Risk.tsx'
import { TenderLink } from './TenderLink.tsx'
import { SCHEME_FAMILIES, useTypeNames } from './typeNames.ts'

const LISTS = ['tenders', 'buyers', 'suppliers'] as const
const SORTS = ['composite', ...SCHEME_FAMILIES] as const
const PAGE_SIZE = 50

type List = (typeof LISTS)[number]
type Sort = (typeof SORTS)[number]
type Level = 'lot' | 'contract' | 'buyer_supplier_pair'

/** How the results of one Risk Indicator that count for the subject came out. */
type IndicatorCounts = {
  indicator_id: string
  indicator_name: Texts
  family: string
  level: Level
  triggered: number
  not_triggered: number
  no_data: number
}

type ListedTender = { id: string; notice_number: string; subject: string; buyer: BuyerRef }

/** What names the subjects of each list. */
type Subjects = { tenders: ListedTender; buyers: ListedBuyer; suppliers: ListedSupplier }

/** One subject of a ranked list, as GET /api/rankings/{list} returns it. */
type Ranked<S> = { subject: S; risk_scores: RiskScores; indicators: IndicatorCounts[] }

/** A page of a ranked list, as GET /api/rankings/{list} returns it. */
type RankedPage<S> = { results: Ranked<S>[]; has_more: boolean }

/** A page of one of the lists, told apart by which. */
type PageOf = { [L in List]: { list: L; page: RankedPage<Subjects[L]> } }[List]

/** What the address asks for: which list, ranked by which score, and which page of it. */
type Asked = { list: List; sort: Sort; page: number }

function asked(search: string): Asked {
  const query = new URLSearchParams(search)
  const list = LISTS.find((name) => name === query.get('list')) ?? 'tenders'
  const sort = SORTS.find((name) => name === query.get('sort')) ?? 'composite'
  const page = Number(query.get('page'))
  return { list, sort, page: Number.isInteger(page) && page > 1 ? page : 1 }
}

/** The address of a list, ranked by a score, at a page; the defaults left out. */
function listPath({ list, sort, page }: Asked): string {
  const query = new URLSearchParams({ list })
  if (sort !== 'composite') query.set('sort', sort)
  if (page > 1) query.set('page', String(page))
  return `/?${query.toString()}`
}

/** The name of the score a list is ranked by: the composite's or a Scheme Family's. */
function useSortName() {
  const { t } = useTranslation()
  const names = useTypeNames()
  return (sort: Sort): string =>
    sort === 'composite' ? t('risk.composite') : names.schemeFamily(sort)
}

/**
 * The home page: the Tenders, Buyers or Suppliers with the highest Risk Scores, one list at
 * a time, each row explained by the Risk Indicators marked for review behind its score.
 * The list, the score it is ranked by and the page come from the address.
 */
export function HomePage({ search }: { search: string }) {
  const { t } = useTranslation()
  const shown = asked(search)

  return (
    <main className="page">
      <h1>{t('home.title')}</h1>
      <div className="intro">
        <p className="note">{t('home.note')}</p>
        <p className="note">
          <GeneratedBadge text={t('generated.homeNote')} />
        </p>
      </div>
      <div className="toolbar">
        <nav className="lists" aria-label={t('home.listsLabel')}>
          <ul>
            {LISTS.map((list) => (
              <li key={list}>
                <a
                  href={listPath({ list, sort: shown.sort, page: 1 })}
                  aria-current={list === shown.list ? 'page' : undefined}
                >
                  {t(`home.list.${list}`)}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <SortForm shown={shown} />
      </div>
      <Ranking shown={shown} />
    </main>
  )
}

/** The score the list is ranked by: the composite or one Scheme Family. A GET form, so the
 * choice is in the address. */
function SortForm({ shown }: { shown: Asked }) {
  const { t } = useTranslation()
  const sortName = useSortName()

  return (
    <form className="inline-form" method="get">
      <input type="hidden" name="list" value={shown.list} />
      <label className="inline-form__field">
        <span>{t('home.sortLabel')}</span>
        <select name="sort" defaultValue={shown.sort}>
          {SORTS.map((sort) => (
            <option key={sort} value={sort}>
              {sortName(sort)}
            </option>
          ))}
        </select>
      </label>
      <button type="submit">{t('home.sortSubmit')}</button>
    </form>
  )
}

function Ranking({ shown }: { shown: Asked }) {
  const { t } = useTranslation()
  const sortName = useSortName()
  const offset = (shown.page - 1) * PAGE_SIZE
  const state = useApi<RankedPage<Subjects[List]>>(
    `/api/rankings/${shown.list}?sort=${shown.sort}&limit=${PAGE_SIZE}&offset=${offset}`,
  )

  return (
    <section className="page__section" aria-labelledby="home-ranking">
      <h2 id="home-ranking">{t(`home.heading.${shown.list}`, { score: sortName(shown.sort) })}</h2>
      {state.status === 'loading' ? (
        <output>{t('home.loading')}</output>
      ) : state.status !== 'loaded' ? (
        <p role="alert">{t('home.failed')}</p>
      ) : state.data.results.length === 0 && shown.page > 1 ? (
        <>
          <p>{t('home.pastTheEnd')}</p>
          <p>
            <a href={listPath({ ...shown, page: 1 })}>{t('home.firstPage')}</a>
          </p>
        </>
      ) : state.data.results.length === 0 ? (
        <p>{t(`home.empty.${shown.list}`)}</p>
      ) : (
        <>
          <ol
            className="cards ranking"
            start={offset + 1}
            style={{ counterReset: `rank ${offset}` }}
          >
            {/* The API answers for the list asked for: its rows name that list's subjects. */}
            <Rows of={{ list: shown.list, page: state.data } as PageOf} />
          </ol>
          <Pages shown={shown} hasMore={state.data.has_more} />
        </>
      )}
    </section>
  )
}

/** The rows of a page, each with the top that names its kind of subject. */
function Rows({ of }: { of: PageOf }) {
  switch (of.list) {
    case 'tenders':
      return of.page.results.map((row) => (
        <Row key={row.subject.id} row={row}>
          <TenderSummary tender={row.subject} />
        </Row>
      ))
    case 'buyers':
      return of.page.results.map((row) => (
        <Row key={row.subject.id} row={row}>
          <BuyerSummary buyer={row.subject} />
        </Row>
      ))
    case 'suppliers':
      return of.page.results.map((row) => (
        <Row key={row.subject.id} row={row}>
          <SupplierSummary supplier={row.subject} />
        </Row>
      ))
  }
}

/** The top of a Tender's row: its subject, linking to its page; its notice number and Buyer. */
function TenderSummary({ tender }: { tender: ListedTender }) {
  const { t } = useTranslation()
  return (
    <>
      <h3>
        <TenderLink id={tender.id}>{tender.subject}</TenderLink>
      </h3>
      <p className="note">
        {t('home.noticeNumber', { number: tender.notice_number })}
        {SEPARATOR}
        <BuyerLink buyer={tender.buyer} />
      </p>
    </>
  )
}

/** One subject: what names it (`children`); its scores; and what explains them. */
function Row({ row, children }: { row: Ranked<unknown>; children: ReactNode }) {
  const { t } = useTranslation()
  const names = useTypeNames()
  const withData = row.risk_scores.families.filter((family) => family.score !== null)
  const marked = row.indicators.filter((indicator) => indicator.triggered > 0)

  return (
    <li className="card">
      {children}
      <dl className="facts scores">
        <Fact label={t('risk.composite')}>
          <ScoreText score={row.risk_scores.composite} />
        </Fact>
        {withData.map((family) => (
          <Fact key={family.family} label={names.schemeFamily(family.family)}>
            <ScoreText score={family} />
          </Fact>
        ))}
      </dl>
      {marked.length === 0 ? (
        <p className="note">{t('home.nothingMarked')}</p>
      ) : (
        <Explanation indicators={marked} />
      )}
    </li>
  )
}

/** The Risk Indicators marked for review that count for the subject, each with how many of
 * its results with data are marked. */
function Explanation({ indicators }: { indicators: IndicatorCounts[] }) {
  const { t } = useTranslation()
  const inLanguage = useInLanguage()

  return (
    <div className="explanation-block">
      <h4>{t('home.explanation')}</h4>
      <dl className="facts explanation">
        {indicators.map((indicator) => (
          <Fact key={indicator.indicator_id} label={inLanguage(indicator.indicator_name)}>
            {t(`home.marked.${indicator.level}`, {
              triggered: indicator.triggered,
              withData: indicator.triggered + indicator.not_triggered,
            })}
            {indicator.no_data > 0 && (
              <span className="facts__line facts__line--quiet">
                {t('home.withoutData', { noData: indicator.no_data })}
              </span>
            )}
          </Fact>
        ))}
      </dl>
    </div>
  )
}

/** Links to the pages before and after this one. */
function Pages({ shown, hasMore }: { shown: Asked; hasMore: boolean }) {
  const { t } = useTranslation()
  if (shown.page === 1 && !hasMore) return null

  return (
    <nav className="pages" aria-label={t('home.pagesLabel')}>
      {shown.page > 1 && (
        <a href={listPath({ ...shown, page: shown.page - 1 })}>{t('home.previous')}</a>
      )}
      <span>{t('home.page', { page: shown.page })}</span>
      {hasMore && <a href={listPath({ ...shown, page: shown.page + 1 })}>{t('home.next')}</a>}
    </nav>
  )
}
