import { lazy, Suspense, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useApi } from './api.ts'
import mark from './assets/argos-mark.png'
import { useFormat } from './format.ts'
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
  import('./TenderGraph.tsx').then((module) => ({ default: module.TenderGraph })),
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

  return (
    <main className="page page--wide">
      <div className={`hero${companyId || tenderId ? ' hero--compact' : ''}`}>
        <div className="hero__text">
          <p className="eyebrow">{t('sandbox.eyebrow')}</p>
          <h1>{t('sandbox.title')}</h1>
          {!companyId && !tenderId && <p className="hero__lead">{t('sandbox.intro')}</p>}
        </div>
        <img className="hero__mark" src={mark} alt="" width="220" height="220" />
      </div>
      {state.status === 'loading' ? (
        <output>{t('sandbox.loading')}</output>
      ) : state.status !== 'loaded' ? (
        <p role="alert">{t('sandbox.failed')}</p>
      ) : tenderId ? (
        <TenderView network={state.data} tenderId={tenderId} companyId={companyId} />
      ) : companyId ? (
        <CompanyView network={state.data} companyId={companyId} />
      ) : (
        <CompanyList network={state.data} />
      )}
    </main>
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

/** Every company, those with the strongest ties first. */
function CompanyList({ network }: { network: SandboxNetwork }) {
  const { t } = useTranslation()
  const rows = network.organisations
    .filter((o) => o.kind === 'supplier')
    .map((company) => {
      const bids = network.tenders.filter((tender) => tender.bidders.includes(company.id))
      const strongest = bids
        .map((tender) => strongestFor(tender, company.id))
        .filter((c): c is SandboxConnection => c !== null)
        .sort((a, b) => b.strength - a.strength)
      return {
        company,
        bids: bids.length,
        won: bids.filter((tender) => tender.winner_id === company.id).length,
        connected: strongest.length,
        strongest: strongest[0] ?? null,
      }
    })
    .sort(
      (a, b) =>
        (b.strongest?.strength ?? 0) - (a.strongest?.strength ?? 0) ||
        b.connected - a.connected ||
        a.company.name.localeCompare(b.company.name),
    )

  return (
    <section className="page__section" aria-labelledby="sandbox-companies">
      <h2 id="sandbox-companies">{t('sandbox.companies.title')}</h2>
      <p className="note">{t('sandbox.companies.intro')}</p>
      <div className="sandbox__table-wrap">
        <table className="sandbox__table">
          <thead>
            <tr>
              <th scope="col">{t('sandbox.companies.name')}</th>
              <th scope="col">{t('sandbox.companies.sector')}</th>
              <th scope="col">{t('sandbox.companies.city')}</th>
              <th scope="col" className="sandbox__number">
                {t('sandbox.companies.bids')}
              </th>
              <th scope="col" className="sandbox__number">
                {t('sandbox.companies.won')}
              </th>
              <th scope="col" className="sandbox__number">
                {t('sandbox.companies.connected')}
              </th>
              <th scope="col">{t('sandbox.companies.strongest')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ company, bids, won, connected, strongest }) => (
              <tr key={company.id}>
                <th scope="row">
                  <a href={companyHref(company.id)}>{company.name}</a>
                </th>
                <td>{company.sector && t(`sandbox.sector.${company.sector}`)}</td>
                <td>{company.city}</td>
                <td className="sandbox__number">{bids}</td>
                <td className="sandbox__number">{won}</td>
                <td className="sandbox__number">{connected}</td>
                <td>
                  <LevelMark connection={strongest} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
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
        <table className="sandbox__table">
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
                <td>{format.date(tender.published)}</td>
                <th scope="row">
                  <a href={tenderHref(tender.id, companyId)}>{tender.number}</a>
                </th>
                <td>{tender.subject}</td>
                <td>{organisations.get(tender.buyer_id)?.name}</td>
                <td className="sandbox__number">{tender.bidders.length}</td>
                <td>
                  {tender.winner_id === companyId
                    ? t('sandbox.company.won')
                    : t('sandbox.company.lost')}
                </td>
                <td>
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
  const [highlight, setHighlight] = useState<Highlight>(null)
  const [person, setPerson] = useState<string | null>(null)
  const tender = network.tenders.find((candidate) => candidate.id === tenderId)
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
      <h2>
        {tender.number} · {tender.subject}
      </h2>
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
        <div className="sandbox__graph">
          <h3>{t('sandbox.tender.graph', { max: network.max_ties })}</h3>
          {connections.length === 0 && (
            <p className="note">{t('sandbox.tender.none', { max: network.max_ties })}</p>
          )}
          <Suspense fallback={<output>{t('sandbox.loading')}</output>}>
            <TenderGraph
              network={network}
              tender={tender}
              focusId={companyId}
              highlight={highlight}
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
  highlight,
  onHighlight,
  onSelectPerson,
}: {
  network: SandboxNetwork
  connections: SandboxConnection[]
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
            <li key={`${connection.from_id}|${connection.to_id}`} className="card">
              <p className="sandbox__kind">
                {connection.kind === 'bidders'
                  ? t('sandbox.tender.bidders_kind')
                  : t('sandbox.tender.buyer_bidder')}
              </p>
              <h4>{t('sandbox.tender.between', { from: from?.name, to: to?.name })}</h4>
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
                        : t('sandbox.tender.path', { strength: path.strength.toFixed(2) })}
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
                            : { path, fromId: connection.from_id, toId: connection.to_id },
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
  const civil = t('sandbox.person.source', { source: t('sandbox.source.civil_registry') })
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
      t('sandbox.person.source', { source: t('sandbox.source.interior_ministry') }),
    ],
    [
      t('sandbox.person.school'),
      person.school
        ? t('sandbox.person.graduated', { name: person.school.name, year: person.school.year })
        : t('sandbox.person.none'),
      education,
    ],
    [
      t('sandbox.person.faculty'),
      person.faculty
        ? t('sandbox.person.graduated', { name: person.faculty.name, year: person.faculty.year })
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
    <section className="page__section card sandbox__card" aria-labelledby="sandbox-person">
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
                      {t('sandbox.person.source', { source: t(`sandbox.source.${role.source}`) })}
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
