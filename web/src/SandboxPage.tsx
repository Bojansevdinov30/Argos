import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import { explainTender, useAssistant } from './assistant.ts'
import mark from './assets/argos-mark.png'
import { useFormat } from './format.ts'
import { navigate } from './navigation.ts'
import {
  type Highlight,
  relationKey,
  type SandboxConnection,
  type SandboxNetwork,
  type SandboxOrganisation,
  type SandboxPerson,
  type SandboxTender,
  type SandboxTie,
  tieKey,
} from './sandbox.ts'
import './sandbox.css'

// The drawing library is most of the app's weight: loaded only when a graph is shown.
const TenderGraph = lazy(() =>
  import('./TenderGraph.tsx').then((module) => ({
    default: module.TenderGraph,
  })),
)

/**
 * The Institutional sandbox, on a made-up world: the companies (/sandbox), the Tenders one
 * company bid in (?company=), and one Tender's graph of the people who connect its Buyer and
 * Bidders (&tender=). Nothing on it is real, and no person on it receives a score (ADR-0001).
 */
export function SandboxPage({ search }: { search: string }) {
  const { t } = useTranslation()
  const state = useApi<SandboxNetwork>('/api/sandbox/network')
  const params = new URLSearchParams(search)
  const companyId = params.get('company')
  const tenderId = params.get('tender')

  const landing = !companyId && !tenderId

  // The sandbox's own links move without a reload, so the assistant's chat stays open.
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      const link = (event.target as Element | null)?.closest?.('a')
      const href = link?.getAttribute('href')
      if (
        !href?.startsWith('/sandbox') ||
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      )
        return
      event.preventDefault()
      navigate(href)
    }
    document.addEventListener('click', onClick)
    return () => document.removeEventListener('click', onClick)
  }, [])

  return (
    <main className="page page--wide">
      <div className={`hero sandbox__hero${landing ? '' : ' hero--compact'}`}>
        <div className="hero__text">
          <p className="eyebrow">{t('sandbox.eyebrow')}</p>
          <h1>{t('sandbox.title')}</h1>
          {landing && <p className="hero__lead">{t('sandbox.intro')}</p>}
          {landing && state.status === 'loaded' && <Stats network={state.data} />}
        </div>
        <img className="hero__mark" src={mark} alt="" width="220" height="220" />
      </div>
      {landing && <Steps />}
      {state.status === 'loading' ? (
        <output>{t('sandbox.loading')}</output>
      ) : state.status !== 'loaded' ? (
        <p role="alert">{t('sandbox.failed')}</p>
      ) : tenderId ? (
        <TenderView
          key={tenderId}
          network={state.data}
          tenderId={tenderId}
          companyId={companyId}
        />
      ) : companyId ? (
        <CompanyView network={state.data} companyId={companyId} />
      ) : (
        <CompanyList network={state.data} params={params} />
      )}
    </main>
  )
}

/** The size of the network, under the lead on the first screen. */
function Stats({ network }: { network: SandboxNetwork }) {
  const { t } = useTranslation()
  const stats = [
    ['companies', network.organisations.filter((o) => o.kind === 'supplier').length],
    ['tenders', network.tenders.length],
    ['persons', network.persons.length],
    ['ties', network.ties.length],
  ] as const
  return (
    <dl className="sandbox__stats" aria-label={t('sandbox.stats.label')}>
      {stats.map(([key, value]) => (
        <div key={key}>
          <dt>{t(`sandbox.stats.${key}`)}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** What the Institutional View does, in three steps. */
function Steps() {
  const { t } = useTranslation()
  const steps = ['join', 'find', 'flag'] as const
  return (
    <section className="sandbox__how" aria-labelledby="sandbox-how">
      <h2 id="sandbox-how" className="visually-hidden">
        {t('sandbox.steps.label')}
      </h2>
      <ol className="sandbox__how-list">
        {steps.map((step, i) => (
          <li key={step}>
            <span className="sandbox__how-number" aria-hidden="true">
              {String(i + 1).padStart(2, '0')}
            </span>
            <h3>{t(`sandbox.steps.${step}.title`)}</h3>
            <p>{t(`sandbox.steps.${step}.text`)}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}

function useLookups(network: SandboxNetwork) {
  return useMemo(() => {
    const persons = new Map(network.persons.map((p) => [p.id, p]))
    const organisations = new Map(network.organisations.map((o) => [o.id, o]))
    const ties = new Map<string, SandboxTie>()
    for (const tie of network.ties) ties.set(tieKey(tie.kind, tie.a, tie.b), tie)
    return { persons, organisations, ties }
  }, [network])
}

function involves(connection: SandboxConnection, id: string): boolean {
  return connection.from_id === id || connection.to_id === id
}

/** The strongest of a company's ties in one Tender, or null when it has none. */
function strongestFor(tender: SandboxTender, id: string): SandboxConnection | null {
  return tender.connections.find((c) => involves(c, id)) ?? null
}

function companyHref(id: string): string {
  return `/sandbox?company=${encodeURIComponent(id)}`
}

function tenderHref(tender: string, company: string | null): string {
  return `/sandbox?${company ? `company=${encodeURIComponent(company)}&` : ''}tender=${encodeURIComponent(tender)}`
}

function LevelMark({ connection }: { connection: SandboxConnection | null }) {
  const { t } = useTranslation()
  if (!connection) return <span className="note">{t('sandbox.companies.none')}</span>
  return (
    <span className={`mark sandbox__level sandbox__level--${connection.level}`}>
      {t(`sandbox.level.${connection.level}`)} · {connection.strength.toFixed(2)}
    </span>
  )
}

type SortKey = 'name' | 'sector' | 'city' | 'bids' | 'won' | 'connected' | 'strongest'
type Direction = 'asc' | 'desc'
type Sorting = { key: SortKey; direction: Direction }
type CompanyRow = {
  company: SandboxOrganisation
  sector: string
  bids: number
  won: number
  connected: number
  strongest: SandboxConnection | null
}

const SORT_KEYS: readonly SortKey[] = [
  'strongest',
  'name',
  'sector',
  'city',
  'bids',
  'won',
  'connected',
]
// The table's columns in order; the counts are right-aligned.
const COLUMNS: readonly SortKey[] = [
  'name',
  'sector',
  'city',
  'bids',
  'won',
  'connected',
  'strongest',
]
const NUMBER_COLUMNS = new Set<SortKey>(['bids', 'won', 'connected'])
const DIRECTIONS: readonly Direction[] = ['asc', 'desc']
const DEFAULT_SORT: Sorting = { key: 'strongest', direction: 'desc' }
// The words a sort order is said in: letters for names, amounts for counts, strength for ties.
const ORDER_WORDS: Record<SortKey, 'text' | 'number' | 'strength'> = {
  name: 'text',
  sector: 'text',
  city: 'text',
  bids: 'number',
  won: 'number',
  connected: 'number',
  strongest: 'strength',
}
const collator = new Intl.Collator(['mk', 'sq', 'en'], {
  sensitivity: 'base',
  numeric: true,
})

function readSorting(params: URLSearchParams): Sorting {
  const key = params.get('sort')
  if (!SORT_KEYS.includes(key as SortKey)) return DEFAULT_SORT
  return {
    key: key as SortKey,
    direction: params.get('dir') === 'desc' ? 'desc' : 'asc',
  }
}

/** Two rows by one column, ascending. Ties in that column fall back to the name. */
function compareBy(key: SortKey, a: CompanyRow, b: CompanyRow): number {
  switch (key) {
    case 'name':
      return collator.compare(a.company.name, b.company.name)
    case 'sector':
      return collator.compare(a.sector, b.sector)
    case 'city':
      return collator.compare(a.company.city ?? '', b.company.city ?? '')
    case 'strongest':
      // A company with no tie sorts below the weakest tie.
      return (
        (a.strongest?.strength ?? -1) - (b.strongest?.strength ?? -1) || a.connected - b.connected
      )
    default:
      return a[key] - b[key]
  }
}

/** Every company, those with the strongest ties first: filtered by sector, city or name,
 * and sorted by any column. The choices stay in the address, so Back returns to them. */
function CompanyList({ network, params }: { network: SandboxNetwork; params: URLSearchParams }) {
  const { t } = useTranslation()
  const [query, setQuery] = useState(params.get('q') ?? '')
  const [sector, setSector] = useState(params.get('sector') ?? '')
  const [city, setCity] = useState(params.get('city') ?? '')
  const [sorting, setSorting] = useState<Sorting>(() => readSorting(params))

  const all = useMemo<CompanyRow[]>(
    () =>
      network.organisations
        .filter((o) => o.kind === 'supplier')
        .map((company) => {
          const bids = network.tenders.filter((tender) => tender.bidders.includes(company.id))
          const strongest = bids
            .map((tender) => strongestFor(tender, company.id))
            .filter((c): c is SandboxConnection => c !== null)
            .sort((a, b) => b.strength - a.strength)
          return {
            company,
            sector: company.sector ? t(`sandbox.sector.${company.sector}`) : '',
            bids: bids.length,
            won: bids.filter((tender) => tender.winner_id === company.id).length,
            connected: strongest.length,
            strongest: strongest[0] ?? null,
          }
        }),
    [network, t],
  )
  const sectors = useMemo(
    () =>
      [
        ...new Map(all.filter((r) => r.company.sector).map((r) => [r.company.sector!, r.sector])),
      ].sort((a, b) => collator.compare(a[1], b[1])),
    [all],
  )
  const cities = useMemo(
    () =>
      [...new Set(all.map((r) => r.company.city).filter((c): c is string => !!c))].sort(
        collator.compare,
      ),
    [all],
  )

  const needle = query.trim().toLocaleLowerCase()
  const sign = sorting.direction === 'asc' ? 1 : -1
  const rows = all
    .filter(
      (r) =>
        (!sector || r.company.sector === sector) &&
        (!city || r.company.city === city) &&
        (!needle || r.company.name.toLocaleLowerCase().includes(needle)),
    )
    .sort(
      (a, b) =>
        sign * compareBy(sorting.key, a, b) || collator.compare(a.company.name, b.company.name),
    )
  const filtered = Boolean(needle || sector || city)
  const changed = filtered || sorting.key !== DEFAULT_SORT.key || sorting.direction !== 'desc'

  // Keep the choices in the address without adding a history entry for each keystroke.
  useEffect(() => {
    const next = new URLSearchParams()
    if (query.trim()) next.set('q', query.trim())
    if (sector) next.set('sector', sector)
    if (city) next.set('city', city)
    if (sorting.key !== DEFAULT_SORT.key || sorting.direction !== DEFAULT_SORT.direction) {
      next.set('sort', sorting.key)
      next.set('dir', sorting.direction)
    }
    const search = next.toString()
    window.history.replaceState(
      null,
      '',
      `${window.location.pathname}${search ? `?${search}` : ''}`,
    )
  }, [query, sector, city, sorting])

  // A first click sorts from least to most (A to Z); a second click turns the order round.
  const sortBy = (key: SortKey) =>
    setSorting((current) =>
      current.key === key
        ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' },
    )
  const reset = () => {
    setQuery('')
    setSector('')
    setCity('')
    setSorting(DEFAULT_SORT)
  }
  const label = (key: SortKey) => t(`sandbox.companies.${key}`)

  const header = (key: SortKey, numeric: boolean) => {
    const active = sorting.key === key
    return (
      <th
        key={key}
        scope="col"
        className={numeric ? 'sandbox__number' : undefined}
        aria-sort={active ? (sorting.direction === 'asc' ? 'ascending' : 'descending') : undefined}
      >
        <button
          type="button"
          className="sandbox__sort"
          data-active={active || undefined}
          onClick={() => sortBy(key)}
        >
          {label(key)}
          <SortIcon direction={active ? sorting.direction : null} />
        </button>
      </th>
    )
  }

  return (
    <section className="page__section" aria-labelledby="sandbox-companies">
      <h2 id="sandbox-companies">{t('sandbox.companies.title')}</h2>
      <p className="note">{t('sandbox.companies.intro')}</p>
      <search className="sandbox__toolbar" aria-label={t('sandbox.filters.label')}>
        <div className="sandbox__field sandbox__field--search">
          <label htmlFor="sandbox-q">{t('sandbox.filters.search')}</label>
          <input
            id="sandbox-q"
            type="search"
            value={query}
            placeholder={t('sandbox.filters.searchPlaceholder')}
            autoComplete="off"
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <div className="sandbox__field">
          <label htmlFor="sandbox-sector">{t('sandbox.filters.sector')}</label>
          <select
            id="sandbox-sector"
            value={sector}
            onChange={(event) => setSector(event.target.value)}
          >
            <option value="">{t('sandbox.filters.allSectors')}</option>
            {sectors.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </div>
        <div className="sandbox__field">
          <label htmlFor="sandbox-city">{t('sandbox.filters.city')}</label>
          <select id="sandbox-city" value={city} onChange={(event) => setCity(event.target.value)}>
            <option value="">{t('sandbox.filters.allCities')}</option>
            {cities.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
        <div className="sandbox__field sandbox__field--sort">
          <label htmlFor="sandbox-sort">{t('sandbox.filters.sort')}</label>
          <select
            id="sandbox-sort"
            value={`${sorting.key}:${sorting.direction}`}
            onChange={(event) => {
              const [key, direction] = event.target.value.split(':') as [SortKey, Direction]
              setSorting({ key, direction })
            }}
          >
            {SORT_KEYS.flatMap((key) =>
              DIRECTIONS.map((direction) => (
                <option key={`${key}:${direction}`} value={`${key}:${direction}`}>
                  {t('sandbox.filters.option', {
                    field: label(key),
                    order: t(`sandbox.filters.order.${ORDER_WORDS[key]}.${direction}`),
                  })}
                </option>
              )),
            )}
          </select>
        </div>
      </search>
      <div className="sandbox__count">
        <output className="note">
          {t('sandbox.filters.shown', {
            shown: rows.length,
            total: all.length,
          })}
        </output>
        {changed && (
          <button type="button" className="sandbox__reset" onClick={reset}>
            {t('sandbox.filters.reset')}
          </button>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="sandbox__empty">{t('sandbox.filters.empty')}</p>
      ) : (
        <div className="sandbox__table-wrap">
          <table className="sandbox__table sandbox__table--companies">
            <thead>
              <tr>{COLUMNS.map((key) => header(key, NUMBER_COLUMNS.has(key)))}</tr>
            </thead>
            <tbody>
              {rows.map(({ company, sector: sectorName, bids, won, connected, strongest }) => (
                <tr key={company.id}>
                  <th scope="row" className="sandbox__cell--name">
                    <a href={companyHref(company.id)}>{company.name}</a>
                  </th>
                  <td className="sandbox__cell--sector" data-label={label('sector')}>
                    {sectorName}
                  </td>
                  <td className="sandbox__cell--city" data-label={label('city')}>
                    {company.city}
                  </td>
                  <td className="sandbox__number" data-label={label('bids')}>
                    {bids}
                  </td>
                  <td className="sandbox__number" data-label={label('won')}>
                    {won}
                  </td>
                  <td className="sandbox__number" data-label={label('connected')}>
                    {connected}
                  </td>
                  <td className="sandbox__cell--strongest">
                    <LevelMark connection={strongest} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

/** The arrows beside a column's name: both when it is not the sort, one when it is. */
function SortIcon({ direction }: { direction: Direction | null }) {
  return (
    <svg className="sandbox__sort-icon" viewBox="0 0 10 14" aria-hidden="true">
      <path d="M5 1 9 5.5H1z" opacity={direction === 'desc' ? 0.25 : direction ? 1 : 0.45} />
      <path d="M5 13 1 8.5h8z" opacity={direction === 'asc' ? 0.25 : direction ? 1 : 0.45} />
    </svg>
  )
}

/** One company: its people and the Tenders it bid in, newest first. */
function CompanyView({ network, companyId }: { network: SandboxNetwork; companyId: string }) {
  const { t } = useTranslation()
  const format = useFormat()
  const { persons, organisations } = useLookups(network)
  const company = organisations.get(companyId)
  if (!company || company.kind !== 'supplier') return <p role="alert">{t('sandbox.failed')}</p>
  const tenders = network.tenders
    .filter((tender) => tender.bidders.includes(companyId))
    .sort((a, b) => b.published.localeCompare(a.published))
  const staff = network.roles.filter((r) => r.organisation_id === companyId)

  return (
    <>
      <nav className="sandbox__crumbs" aria-label={t('sandbox.companies.title')}>
        <a href="/sandbox">{t('sandbox.company.back')}</a>
      </nav>
      <h2>{company.name}</h2>
      <p className="note">
        {[company.sector && t(`sandbox.sector.${company.sector}`), company.city]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <h3>{t('sandbox.company.staff')}</h3>
      <ul className="sandbox__staff">
        {staff.map((role) => (
          <li key={`${role.person_id}|${role.role}`}>
            {persons.get(role.person_id)?.name} · {t(`sandbox.role.${role.role}`)}
          </li>
        ))}
      </ul>
      <h3>{t('sandbox.company.tenders', { count: tenders.length })}</h3>
      <div className="sandbox__table-wrap">
        <table className="sandbox__table sandbox__table--tenders">
          <thead>
            <tr>
              <th scope="col">{t('sandbox.company.published')}</th>
              <th scope="col">{t('sandbox.company.number')}</th>
              <th scope="col">{t('sandbox.company.subject')}</th>
              <th scope="col">{t('sandbox.company.buyer')}</th>
              <th scope="col" className="sandbox__number">
                {t('sandbox.company.bidders')}
              </th>
              <th scope="col">{t('sandbox.company.outcome')}</th>
              <th scope="col">{t('sandbox.company.connections')}</th>
            </tr>
          </thead>
          <tbody>
            {tenders.map((tender) => (
              <tr key={tender.id}>
                <td
                  className="sandbox__cell--published"
                  data-label={t('sandbox.company.published')}
                >
                  {format.date(tender.published)}
                </td>
                <th scope="row" className="sandbox__cell--name">
                  <a href={tenderHref(tender.id, companyId)}>{tender.number}</a>
                </th>
                <td className="sandbox__cell--subject">{tender.subject}</td>
                <td className="sandbox__cell--buyer" data-label={t('sandbox.company.buyer')}>
                  {organisations.get(tender.buyer_id)?.name}
                </td>
                <td
                  className="sandbox__number sandbox__cell--bidders"
                  data-label={t('sandbox.company.bidders')}
                >
                  {tender.bidders.length}
                </td>
                <td className="sandbox__cell--outcome">
                  {tender.winner_id === companyId ? (
                    <span className="mark sandbox__outcome--won">{t('sandbox.company.won')}</span>
                  ) : (
                    <span className="mark">{t('sandbox.company.lost')}</span>
                  )}
                </td>
                <td className="sandbox__cell--strongest">
                  <LevelMark connection={strongestFor(tender, companyId)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** One Tender: its parties, the graph of the people who connect them, and the same ties
 * as text. */
function TenderView({
  network,
  tenderId,
  companyId,
}: {
  network: SandboxNetwork
  tenderId: string
  companyId: string | null
}) {
  const { t } = useTranslation()
  const format = useFormat()
  const { organisations } = useLookups(network)
  const [person, setPerson] = useState<string | null>(null)
  const graphBox = useRef<HTMLDivElement>(null)
  const tender = network.tenders.find((candidate) => candidate.id === tenderId)

  // The connection the assistant's last answer is about, when it is in this Tender.
  const { focus } = useAssistant()
  // A path picked by hand lasts until the assistant's next answer.
  const [picked, setPicked] = useState<{ highlight: Highlight; under: typeof focus }>({
    highlight: null,
    under: focus,
  })
  const highlight = picked.under === focus ? picked.highlight : null
  const setHighlight = (next: Highlight) => setPicked({ highlight: next, under: focus })
  const aiConnection = useMemo(() => {
    if (!tender || focus?.tender_id !== tender.id || !focus.from_id || !focus.to_id) return null
    const pair = new Set([focus.from_id, focus.to_id])
    return tender.connections.find((c) => pair.has(c.from_id) && pair.has(c.to_id)) ?? null
  }, [tender, focus])
  const assistantMark = useMemo(
    () =>
      aiConnection
        ? { fromId: aiConnection.from_id, toId: aiConnection.to_id, paths: aiConnection.paths }
        : null,
    [aiConnection],
  )
  // A new answer brings the graph into view.
  useEffect(() => {
    if (focus?.tender_id !== tenderId) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    graphBox.current?.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' })
  }, [focus, tenderId])

  if (!tender) return <p role="alert">{t('sandbox.failed')}</p>
  const company = companyId ? organisations.get(companyId) : undefined
  // The company the visitor came from first, then the strongest.
  const connections = [...tender.connections].sort(
    (a, b) =>
      Number(companyId !== null && involves(b, companyId)) -
        Number(companyId !== null && involves(a, companyId)) || b.strength - a.strength,
  )

  return (
    <>
      <nav className="sandbox__crumbs" aria-label={t('sandbox.companies.title')}>
        <a href="/sandbox">{t('sandbox.company.back')}</a>
        {company && (
          <>
            {' › '}
            <a href={companyHref(company.id)}>{company.name}</a>
          </>
        )}
      </nav>
      <div className="sandbox__tender-head">
        <h2>
          {tender.number} · {tender.subject}
        </h2>
        <button
          type="button"
          className="assistant-explain"
          onClick={() =>
            explainTender(tender.id, t('assistant.explainPrompt', { number: tender.number }))
          }
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path
              d="M8 1.5l1.4 3.6 3.6 1.4-3.6 1.4L8 11.5 6.6 7.9 3 6.5l3.6-1.4zM12.5 10.5l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6z"
              fill="currentColor"
            />
          </svg>
          {t('assistant.explain')}
        </button>
      </div>
      <p className="note">
        {t('sandbox.tender.facts', {
          buyer: organisations.get(tender.buyer_id)?.name,
          date: format.date(tender.published),
          value: format.denars(tender.value_without_vat),
        })}
      </p>
      <p className="sandbox__bidders">
        <strong>{t('sandbox.tender.bidders')}:</strong>{' '}
        {tender.bidders.map((id, i) => (
          <span key={id}>
            {i > 0 && ', '}
            <a href={companyHref(id)} className={id === companyId ? 'sandbox__focus' : undefined}>
              {organisations.get(id)?.name}
            </a>
            {id === tender.winner_id && ` (${t('sandbox.tender.winner')})`}
          </span>
        ))}
      </p>
      <div className="sandbox">
        <div className="sandbox__graph" ref={graphBox}>
          <h3>{t('sandbox.tender.graph', { max: network.max_ties })}</h3>
          {aiConnection && !highlight && (
            <output className="sandbox__ai-note">
              {t('assistant.lit', {
                from: organisations.get(aiConnection.from_id)?.name,
                to: organisations.get(aiConnection.to_id)?.name,
              })}
            </output>
          )}
          {connections.length === 0 && (
            <p className="note">{t('sandbox.tender.none', { max: network.max_ties })}</p>
          )}
          <Suspense fallback={<output>{t('sandbox.loading')}</output>}>
            <TenderGraph
              network={network}
              tender={tender}
              focusId={companyId}
              highlight={highlight}
              assistantMark={assistantMark}
              selectedPerson={person}
              onSelectPerson={setPerson}
            />
          </Suspense>
        </div>
        <aside className="sandbox__side">
          {person && <PersonCard network={network} id={person} onClose={() => setPerson(null)} />}
          {connections.length > 0 && (
            <Connections
              network={network}
              connections={connections}
              assistantPick={aiConnection}
              highlight={highlight}
              onHighlight={setHighlight}
              onSelectPerson={setPerson}
            />
          )}
        </aside>
      </div>
    </>
  )
}

function Connections({
  network,
  connections,
  assistantPick,
  highlight,
  onHighlight,
  onSelectPerson,
}: {
  network: SandboxNetwork
  connections: SandboxConnection[]
  assistantPick: SandboxConnection | null
  highlight: Highlight
  onHighlight: (highlight: Highlight) => void
  onSelectPerson: (id: string) => void
}) {
  const { t } = useTranslation()
  const { persons, organisations, ties } = useLookups(network)
  const roleText = (personId: string, organisation: SandboxOrganisation | undefined) => {
    const names = network.roles
      .filter((r) => r.person_id === personId && r.organisation_id === organisation?.id)
      .map((r) => t(`sandbox.role.${r.role}`))
    return names.length ? `${names.join(', ')}, ${organisation?.name}` : null
  }

  return (
    <section className="page__section" aria-labelledby="sandbox-connections">
      <h3 id="sandbox-connections">{t('sandbox.tender.connections')}</h3>
      <ol className="cards sandbox__list">
        {connections.map((connection) => {
          const from = organisations.get(connection.from_id)
          const to = organisations.get(connection.to_id)
          return (
            <li
              key={`${connection.from_id}|${connection.to_id}`}
              className="card"
              data-assistant={connection === assistantPick || undefined}
            >
              <p className="sandbox__kind">
                {connection.kind === 'bidders'
                  ? t('sandbox.tender.bidders_kind')
                  : t('sandbox.tender.buyer_bidder')}
              </p>
              <h4>
                {t('sandbox.tender.between', {
                  from: from?.name,
                  to: to?.name,
                })}
              </h4>
              <p className="marks">
                <LevelMark connection={connection} />
              </p>
              {connection.kind === 'bidders' && (
                <p className="note">{t('sandbox.tender.biddersNote')}</p>
              )}
              {connection.paths.map((path) => {
                const shown =
                  highlight?.path === path &&
                  highlight.fromId === connection.from_id &&
                  highlight.toId === connection.to_id
                return (
                  <div key={path.persons.join('>')} className="sandbox__path">
                    <p className="sandbox__path-title">
                      {path.ties.length === 0
                        ? t('sandbox.tender.samePerson')
                        : t('sandbox.tender.path', {
                            strength: path.strength.toFixed(2),
                          })}
                    </p>
                    <ol className="sandbox__steps">
                      {path.persons.map((id, i) => {
                        const at = [
                          i === 0 ? roleText(id, from) : null,
                          i === path.persons.length - 1 ? roleText(id, to) : null,
                        ].filter(Boolean)
                        return (
                          <li key={id}>
                            {i > 0 && (
                              <span className="sandbox__relation">
                                {t(
                                  `sandbox.relation.${relationKey(path.ties[i - 1], path.persons[i - 1], ties, id)}`,
                                )}
                              </span>
                            )}
                            <button
                              type="button"
                              className="sandbox__person"
                              onClick={() => onSelectPerson(id)}
                            >
                              {persons.get(id)?.name}
                            </button>
                            {at.length > 0 && <span className="note"> ({at.join('; ')})</span>}
                          </li>
                        )
                      })}
                    </ol>
                    <button
                      type="button"
                      aria-pressed={shown}
                      className="sandbox__show"
                      onClick={() =>
                        onHighlight(
                          shown
                            ? null
                            : {
                                path,
                                fromId: connection.from_id,
                                toId: connection.to_id,
                              },
                        )
                      }
                    >
                      {shown ? t('sandbox.tender.shown') : t('sandbox.tender.show')}
                    </button>
                  </div>
                )
              })}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

/** One person's records, each with the registry it would come from. No score (ADR-0001). */
function PersonCard({
  network,
  id,
  onClose,
}: {
  network: SandboxNetwork
  id: string
  onClose: () => void
}) {
  const { t } = useTranslation()
  const { persons, organisations } = useLookups(network)
  const card = useRef<HTMLElement>(null)
  // On a narrow screen the card opens below the graph, out of sight: bring it into view.
  useEffect(() => {
    if (!window.matchMedia('(max-width: 60rem)').matches) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    card.current?.scrollIntoView({
      behavior: still ? 'auto' : 'smooth',
      block: 'start',
    })
  }, [id])
  const person = persons.get(id)
  if (!person) return null

  const related = (kind: SandboxTie['kind'], test: (tie: SandboxTie) => boolean) =>
    network.ties
      .filter((tie) => tie.kind === kind && (tie.a === id || tie.b === id) && test(tie))
      .map((tie) => persons.get(tie.a === id ? tie.b : tie.a))
      .filter((p): p is SandboxPerson => p !== undefined)
  const parents = related('parent', (tie) => tie.b === id)
  const children = related('parent', (tie) => tie.a === id)
  const names = (people: SandboxPerson[]) =>
    people.length ? people.map((p) => p.name).join(', ') : t('sandbox.person.none')
  const civil = t('sandbox.person.source', {
    source: t('sandbox.source.civil_registry'),
  })
  const education = t('sandbox.person.source', {
    source: t('sandbox.source.education_ministry'),
  })

  const rows: [string, string, string | null][] = [
    [t('sandbox.person.embg'), person.embg, civil],
    [t('sandbox.person.personKey'), person.person_key, null],
    [t('sandbox.person.born'), String(person.birth_year), civil],
    [
      t('sandbox.person.address'),
      person.address,
      t('sandbox.person.source', {
        source: t('sandbox.source.interior_ministry'),
      }),
    ],
    [
      t('sandbox.person.school'),
      person.school
        ? t('sandbox.person.graduated', {
            name: person.school.name,
            year: person.school.year,
          })
        : t('sandbox.person.none'),
      education,
    ],
    [
      t('sandbox.person.faculty'),
      person.faculty
        ? t('sandbox.person.graduated', {
            name: person.faculty.name,
            year: person.faculty.year,
          })
        : t('sandbox.person.none'),
      education,
    ],
    [t('sandbox.person.mother'), names(parents.filter((p) => p.sex === 'f')), civil],
    [t('sandbox.person.father'), names(parents.filter((p) => p.sex === 'm')), civil],
    [t('sandbox.person.spouse'), names(related('spouse', () => true)), civil],
    [t('sandbox.person.siblings'), names(related('sibling', () => true)), civil],
    [t('sandbox.person.children'), names(children), civil],
  ]
  const roles = network.roles.filter((r) => r.person_id === id)

  return (
    <section
      ref={card}
      className="page__section card sandbox__card"
      aria-labelledby="sandbox-person"
    >
      <div className="sandbox__card-head">
        <h2 id="sandbox-person">
          {person.name}
          <span className="visually-hidden"> · {t('sandbox.person.title')}</span>
        </h2>
        <button type="button" onClick={onClose}>
          {t('sandbox.person.close')}
        </button>
      </div>
      <dl className="sandbox__facts">
        {rows.map(([label, value, source]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {value}
              {source && <span className="note sandbox__source">{source}</span>}
            </dd>
          </div>
        ))}
        <div>
          <dt>{t('sandbox.person.roles')}</dt>
          <dd>
            {roles.length === 0
              ? t('sandbox.person.none')
              : roles.map((role) => (
                  <span key={`${role.organisation_id}|${role.role}`} className="sandbox__role">
                    {t('sandbox.person.roleAt', {
                      role: t(`sandbox.role.${role.role}`),
                      organisation: organisations.get(role.organisation_id)?.name,
                    })}
                    <span className="note sandbox__source">
                      {t('sandbox.person.source', {
                        source: t(`sandbox.source.${role.source}`),
                      })}
                    </span>
                  </span>
                ))}
          </dd>
        </div>
      </dl>
      <p className="note">{t('sandbox.person.noScore')}</p>
    </section>
  )
}
