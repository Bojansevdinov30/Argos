import { lazy, Suspense } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import {
  type AwardGraphData,
  evidenceSentences,
  MOST_UNEXPECTED,
  type ModelRun,
  mostUnexpected,
  scoreText,
} from './awardLinks.ts'
import { BuyerLink } from './BuyerLink.tsx'
import { useFormat } from './format.ts'

// The graph's drawing library is most of the app's weight: loaded only when the graph is shown.
const AwardGraph = lazy(() =>
  import('./AwardGraph.tsx').then((module) => ({ default: module.AwardGraph })),
)

const VIEWS = ['graph', 'table'] as const
type View = (typeof VIEWS)[number]
const TABLE_SIZE = MOST_UNEXPECTED

/**
 * The experimental model: the Buyers and Suppliers linked by their Awards, drawn as a graph,
 * or listed as a table, with the unexpected Award links the GNN marks for review.
 */
export function ModelPage({ search }: { search: string }) {
  const { t } = useTranslation()
  const state = useApi<AwardGraphData>('/api/models/award-links')
  const view: View =
    VIEWS.find((name) => name === new URLSearchParams(search).get('view')) ?? 'graph'

  return (
    <main className="page page--wide">
      <h1>{t('model.title')}</h1>
      <p className="marks">
        <span className="mark mark--experimental">{t('model.experimental')}</span>
      </p>
      <p className="note">{t('model.intro')}</p>
      {state.status === 'loaded' && <RunFacts run={state.data.model} />}
      <nav className="lists" aria-label={t('model.viewsLabel')}>
        <ul>
          {VIEWS.map((name) => (
            <li key={name}>
              <a
                href={name === 'graph' ? '/model' : `/model?view=${name}`}
                aria-current={name === view ? 'page' : undefined}
              >
                {t(`model.view.${name}`)}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      {state.status === 'loading' ? (
        <output>{t('model.loading')}</output>
      ) : state.status !== 'loaded' ? (
        <p role="alert">{t('model.failed')}</p>
      ) : view === 'graph' ? (
        <Suspense fallback={<output>{t('model.loading')}</output>}>
          <AwardGraph data={state.data} />
        </Suspense>
      ) : (
        <AwardTable data={state.data} />
      )}
    </main>
  )
}

/** What the scores come from: the model's test metrics beside its baselines, and when. */
function RunFacts({ run }: { run: ModelRun | null }) {
  const { t } = useTranslation()
  const format = useFormat()
  if (!run) return <p className="note">{t('model.notScored')}</p>
  const metric = (key: string) => {
    const value = run.metrics?.[key]
    return typeof value === 'number' ? value.toFixed(2) : null
  }
  const auc = metric('auc')
  const baselineAuc = metric('baseline_auc')
  const featuresAuc = metric('features_auc')
  return (
    <p className="note">
      {[
        t('model.scored', { count: run.scored_links }),
        auc &&
          t('model.metrics', {
            auc,
            ap: metric('average_precision') ?? '–',
          }),
        baselineAuc && t('model.baseline', { auc: baselineAuc }),
        featuresAuc && t('model.featuresBaseline', { auc: featuresAuc }),
        run.computed_at && t('model.computedAt', { when: format.dateTime(run.computed_at) }),
      ]
        .filter(Boolean)
        .join(' · ')}
    </p>
  )
}

/** The same pairs as text: the most unexpected first where the model has scored them,
 * otherwise those with the most Contracts. */
function AwardTable({ data }: { data: AwardGraphData }) {
  const { t } = useTranslation()
  const format = useFormat()
  const buyers = new Map(data.buyers.map((buyer) => [buyer.id, buyer]))
  const suppliers = new Map(data.suppliers.map((supplier) => [supplier.id, supplier]))
  const scored = data.links.some((link) => link.score !== null)
  const rows = scored
    ? [...mostUnexpected(data.links)]
    : [...data.links].sort((a, b) => b.contracts - a.contracts).slice(0, TABLE_SIZE)

  return (
    <section className="page__section" aria-labelledby="award-table">
      <h2 id="award-table">
        {scored
          ? t('model.table.unexpected', { count: rows.length })
          : t('model.table.mostContracts', { count: rows.length })}
      </h2>
      <ol className="cards ranking">
        {rows.map((link) => {
          const buyer = buyers.get(link.buyer_id)
          const supplier = suppliers.get(link.supplier_id)
          return (
            <li key={`${link.buyer_id}|${link.supplier_id}`} className="card">
              <h3>
                {buyer && <BuyerLink buyer={buyer} />}
                {' → '}
                {supplier && (
                  <a href={`/suppliers/${encodeURIComponent(supplier.id)}`}>{supplier.name}</a>
                )}
              </h3>
              <p className="note">
                {[
                  t('model.tip.contracts', { count: link.contracts }),
                  link.value_without_vat === null ? null : format.denars(link.value_without_vat),
                  link.score === null
                    ? null
                    : t('model.tip.score', { score: scoreText(link.score, t, format.share) }),
                  link.rank_percentile === null
                    ? null
                    : t('model.tip.rank', { percent: format.share(link.rank_percentile / 100) }),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              {evidenceSentences(link, t).length > 0 && (
                <ul className="evidence__records">
                  {evidenceSentences(link, t).map((sentence) => (
                    <li key={sentence}>{sentence}</li>
                  ))}
                </ul>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
