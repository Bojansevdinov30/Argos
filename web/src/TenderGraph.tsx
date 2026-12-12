import ForceGraph from 'force-graph'
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import {
  type Highlight,
  type SandboxNetwork,
  type SandboxPath,
  type SandboxTender,
  TIE_COLORS,
  TIE_KINDS,
  type TieKind,
  tieKey,
  WEAK_TIES,
} from './sandbox.ts'

const BUYER_COLOR = '#1b1718'
const BIDDER_COLOR = '#2a9d8f'
const WINNER_COLOR = '#146356'
const BUYER_PERSON = '#8f8583'
const BIDDER_PERSON = '#7cc7bd'
const BOTH_SIDES = '#ba1629'
const OTHER_PERSON = '#adb5bd'
const ROLE_LINK = 'rgba(74, 85, 99, 0.5)'
const BID_LINK = 'rgba(29, 78, 137, 0.16)'
const DIMMED = 'rgba(200, 205, 212, 0.3)'

// The legend's entries: a key of sandbox.legend, its colour, and whether it is a square.
const LEGEND = [
  ['buyer', BUYER_COLOR, true],
  ['winner', WINNER_COLOR, true],
  ['bidder', BIDDER_COLOR, true],
  ['buyerPerson', BUYER_PERSON, false],
  ['supplierPerson', BIDDER_PERSON, false],
  ['bothSides', BOTH_SIDES, false],
  ['other', OTHER_PERSON, false],
] as const

type Side = 'buyer' | 'bidder' | 'both' | 'other'

type Node = {
  id: string // `o:{organisation id}` or `p:{person id}`
  entityId: string
  kind: 'buyer' | 'bidder' | 'winner' | 'person'
  name: string
  side: Side
  detail: string
  focus: boolean // The company the visitor came from
  neighbours: Set<Node>
  links: Set<Link>
  x?: number
  y?: number
  vx?: number
  vy?: number
}

type Link = {
  key: string
  source: string | Node
  target: string | Node
  kind: TieKind | 'role' | 'bid'
  winner: boolean
  label: string
}

function escapeHtml(text: string): string {
  return text.replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c,
  )
}

function endOf(end: string | Node): Node {
  return end as Node
}

/**
 * One Tender's parties and the people who connect them within the sandbox's tie limit:
 * the Buyer and the Bidders as squares (the winner darker), the people on the paths as
 * dots, ties coloured by kind (weak ties also dashed), roles as grey dashes and bids as pale
 * bands. Hovering names a person or a tie; clicking a person opens their card. A path
 * picked in the list dims everything else, as do the paths of a connection the assistant
 * explains, which the view also zooms to. The list beside the graph says the same in text.
 */
export function TenderGraph({
  network,
  tender,
  focusId,
  highlight,
  assistantMark = null,
  selectedPerson,
  onSelectPerson,
}: {
  network: SandboxNetwork
  tender: SandboxTender
  focusId: string | null
  highlight: Highlight
  assistantMark?: { fromId: string; toId: string; paths: SandboxPath[] } | null
  selectedPerson: string | null
  onSelectPerson: (id: string) => void
}) {
  const { t } = useTranslation()
  const container = useRef<HTMLDivElement>(null)
  const graphRef = useRef<ForceGraph<Node, Link> | null>(null)

  const { nodes, links, kinds, personCount } = useMemo(() => {
    const organisations = new Map(network.organisations.map((o) => [o.id, o]))
    const persons = new Map(network.persons.map((p) => [p.id, p]))
    const ties = new Map(network.ties.map((tie) => [tieKey(tie.kind, tie.a, tie.b), tie]))
    const parties = new Set([tender.buyer_id, ...tender.bidders])
    const onPaths = new Set<string>()
    for (const connection of tender.connections)
      for (const path of connection.paths) for (const id of path.persons) onPaths.add(id)

    const nodes = new Map<string, Node>()
    const addOrganisation = (id: string, kind: 'buyer' | 'bidder' | 'winner') => {
      const organisation = organisations.get(id)
      if (!organisation) return
      nodes.set(`o:${id}`, {
        id: `o:${id}`,
        entityId: id,
        kind,
        name: organisation.name,
        side: kind === 'buyer' ? 'buyer' : 'bidder',
        detail: [
          t(`sandbox.legend.${kind}`),
          organisation.sector ? t(`sandbox.sector.${organisation.sector}`) : null,
          organisation.city,
        ]
          .filter(Boolean)
          .join(' · '),
        focus: id === focusId,
        neighbours: new Set(),
        links: new Set(),
      })
    }
    addOrganisation(tender.buyer_id, 'buyer')
    for (const bidder of tender.bidders)
      addOrganisation(bidder, bidder === tender.winner_id ? 'winner' : 'bidder')

    const roles = network.roles.filter((r) => onPaths.has(r.person_id) && parties.has(r.organisation_id))
    for (const id of onPaths) {
      const person = persons.get(id)
      if (!person) continue
      const own = roles.filter((r) => r.person_id === id)
      const atBuyer = own.some((r) => r.organisation_id === tender.buyer_id)
      const atBidder = own.some((r) => r.organisation_id !== tender.buyer_id)
      nodes.set(`p:${id}`, {
        id: `p:${id}`,
        entityId: id,
        kind: 'person',
        name: person.name,
        side: atBuyer && atBidder ? 'both' : atBuyer ? 'buyer' : atBidder ? 'bidder' : 'other',
        detail: [
          t('sandbox.tip.born', { year: person.birth_year }),
          ...own.map((r) =>
            t('sandbox.person.roleAt', {
              role: t(`sandbox.role.${r.role}`),
              organisation: organisations.get(r.organisation_id)?.name,
            }),
          ),
        ].join(' · '),
        focus: false,
        neighbours: new Set(),
        links: new Set(),
      })
    }

    const links: Link[] = []
    const seen = new Set<string>()
    const add = (link: Link) => {
      const source = nodes.get(link.source as string)
      const target = nodes.get(link.target as string)
      if (!source || !target || seen.has(link.key)) return
      seen.add(link.key)
      links.push(link)
      source.neighbours.add(target)
      target.neighbours.add(source)
      source.links.add(link)
      target.links.add(link)
    }
    for (const bidder of tender.bidders) {
      const winner = bidder === tender.winner_id
      add({
        key: `bid|${bidder}`,
        source: `o:${tender.buyer_id}`,
        target: `o:${bidder}`,
        kind: 'bid',
        winner,
        label: `<strong>${escapeHtml(organisations.get(bidder)?.name ?? '')}</strong><br>${escapeHtml(
          `${t('sandbox.legend.bidder')}${winner ? `, ${t('sandbox.tender.winner')}` : ''}`,
        )}`,
      })
    }
    const kinds = new Set<TieKind>()
    for (const connection of tender.connections)
      for (const path of connection.paths)
        path.ties.forEach((kind, i) => {
          const tie = ties.get(tieKey(kind, path.persons[i], path.persons[i + 1]))
          if (!tie) return
          kinds.add(kind)
          add({
            key: tieKey(kind, tie.a, tie.b),
            source: `p:${tie.a}`,
            target: `p:${tie.b}`,
            kind,
            winner: false,
            label: [
              `<strong>${escapeHtml(t(`sandbox.tie.${kind}`))}</strong>`,
              escapeHtml(`${persons.get(tie.a)?.name} – ${persons.get(tie.b)?.name}`),
              tie.detail ? escapeHtml(tie.detail) : null,
              escapeHtml(t('sandbox.person.source', { source: t(`sandbox.source.${tie.source}`) })),
            ]
              .filter(Boolean)
              .join('<br>'),
          })
        })
    const byPair = new Map<string, string[]>()
    for (const role of roles) {
      const key = `role|${role.person_id}|${role.organisation_id}`
      byPair.set(key, [...(byPair.get(key) ?? []), t(`sandbox.role.${role.role}`)])
    }
    for (const [key, names] of byPair) {
      const [, person, organisation] = key.split('|')
      add({
        key,
        source: `p:${person}`,
        target: `o:${organisation}`,
        kind: 'role',
        winner: false,
        label: `<strong>${escapeHtml(persons.get(person)?.name ?? '')}</strong><br>${escapeHtml(
          `${names.join(', ')} · ${organisations.get(organisation)?.name ?? ''}`,
        )}`,
      })
    }
    return { nodes: [...nodes.values()], links, kinds, personCount: onPaths.size }
  }, [network, tender, focusId, t])

  // What the canvas callbacks read: kept current without rebuilding the graph.
  const marked = useRef<{ nodes: Set<string>; links: Set<string> } | null>(null)
  const selected = useRef<string | null>(null)
  const zoomTarget = useRef<Set<string> | null>(null) // The assistant's connection's nodes
  useLayoutEffect(() => {
    selected.current = selectedPerson ? `p:${selectedPerson}` : null
    // A path picked by hand wins over the assistant's connection.
    const shown = highlight
      ? [highlight]
      : assistantMark
        ? assistantMark.paths.map((path) => ({
            path,
            fromId: assistantMark.fromId,
            toId: assistantMark.toId,
          }))
        : []
    zoomTarget.current = null
    if (shown.length === 0) {
      marked.current = null
      return
    }
    const nodeIds = new Set<string>()
    const linkKeys = new Set<string>()
    for (const { path, fromId, toId } of shown) {
      const first = path.persons[0]
      const last = path.persons[path.persons.length - 1]
      for (const key of [`role|${first}|${fromId}`, `role|${last}|${toId}`, `bid|${fromId}`, `bid|${toId}`])
        linkKeys.add(key)
      path.ties.forEach((kind, i) => linkKeys.add(tieKey(kind, path.persons[i], path.persons[i + 1])))
      for (const id of [`o:${fromId}`, `o:${toId}`, ...path.persons.map((p) => `p:${p}`)])
        nodeIds.add(id)
    }
    marked.current = { nodes: nodeIds, links: linkKeys }
    if (!highlight) zoomTarget.current = nodeIds
  }, [highlight, assistantMark, selectedPerson])

  // Zoom to the assistant's connection once the graph has settled.
  useEffect(() => {
    if (!assistantMark || highlight) return
    const timer = window.setTimeout(() => {
      const nodeIds = zoomTarget.current
      if (nodeIds) graphRef.current?.zoomToFit(600, 70, (node) => nodeIds.has(node.id))
    }, 350)
    return () => window.clearTimeout(timer)
  }, [assistantMark, highlight])

  const select = useRef(onSelectPerson)
  useLayoutEffect(() => {
    select.current = onSelectPerson
  })

  useEffect(() => {
    const element = container.current
    if (!element) return
    let hovered: { nodes: Set<Node>; links: Set<Link> } | null = null

    const lit = (node: Node) =>
      hovered ? hovered.nodes.has(node) : marked.current ? marked.current.nodes.has(node.id) : true
    const litLink = (link: Link) =>
      hovered
        ? hovered.links.has(link)
        : marked.current
          ? marked.current.links.has(link.key)
          : true
    const colourOf = (node: Node) =>
      ({
        buyer: BUYER_COLOR,
        winner: WINNER_COLOR,
        bidder: BIDDER_COLOR,
        person: {
          buyer: BUYER_PERSON,
          bidder: BIDDER_PERSON,
          both: BOTH_SIDES,
          other: OTHER_PERSON,
        }[node.side],
      })[node.kind]

    const graph = new ForceGraph<Node, Link>(element)
      .width(element.clientWidth)
      .height(element.clientHeight)
      .backgroundColor('#ffffff')
      .nodeId('id')
      .nodeLabel(
        (node) =>
          `<div class="graph-tip"><strong>${escapeHtml(node.name)}</strong><br>${escapeHtml(node.detail)}</div>`,
      )
      .nodeCanvasObject((node, context, scale) => {
        if (node.x === undefined || node.y === undefined) return
        const on = lit(node)
        const isSelected = selected.current === node.id
        context.fillStyle = on ? colourOf(node) : DIMMED
        let below = 0
        if (node.kind === 'person') {
          const radius = isSelected ? 7 : 5
          context.beginPath()
          context.arc(node.x, node.y, radius, 0, 2 * Math.PI)
          context.fill()
          context.lineWidth = isSelected ? 2 : 1
          context.strokeStyle = isSelected ? '#1b1f24' : '#ffffff'
          context.stroke()
          below = radius + 2
        } else {
          const half = node.kind === 'buyer' ? 11 : 9
          context.beginPath()
          context.roundRect(node.x - half, node.y - half, half * 2, half * 2, 3)
          context.fill()
          if (node.focus) {
            context.lineWidth = 2.5
            context.strokeStyle = on ? '#ba1629' : DIMMED
            context.stroke()
          }
          below = half + 3
        }
        const size = Math.max((node.kind === 'person' ? 10 : 12) / scale, 1.5) * Math.min(scale, 1.6)
        context.font = `${node.kind === 'person' ? 400 : 600} ${size}px system-ui, sans-serif`
        context.textAlign = 'center'
        context.textBaseline = 'top'
        context.lineWidth = size / 4
        context.strokeStyle = 'rgba(255, 255, 255, 0.9)'
        context.strokeText(node.name, node.x, node.y + below)
        context.fillStyle = on ? '#1b1f24' : 'rgba(27, 31, 36, 0.3)'
        context.fillText(node.name, node.x, node.y + below)
      })
      .nodePointerAreaPaint((node, colour, context) => {
        if (node.x === undefined || node.y === undefined) return
        context.fillStyle = colour
        context.beginPath()
        context.arc(node.x, node.y, node.kind === 'person' ? 8 : 12, 0, 2 * Math.PI)
        context.fill()
      })
      .linkColor((link) =>
        !litLink(link)
          ? DIMMED
          : link.kind === 'role'
            ? ROLE_LINK
            : link.kind === 'bid'
              ? BID_LINK
              : TIE_COLORS[link.kind],
      )
      .linkWidth((link) => {
        const boost = (hovered ?? marked.current) && litLink(link) ? 1.6 : 1
        return (link.kind === 'bid' ? (link.winner ? 10 : 5) : link.kind === 'role' ? 1 : 2.5) * boost
      })
      .linkLineDash((link) =>
        link.kind === 'role' ? [3, 3] : link.kind !== 'bid' && WEAK_TIES.has(link.kind) ? [6, 3] : null,
      )
      .linkLabel((link) => `<div class="graph-tip">${link.label}</div>`)
      .linkHoverPrecision(6)
      .onNodeHover((node) => {
        hovered = node ? { nodes: new Set([node, ...node.neighbours]), links: node.links } : null
        element.style.cursor = node?.kind === 'person' ? 'pointer' : ''
      })
      .onLinkHover((link) => {
        hovered = link
          ? { nodes: new Set([endOf(link.source), endOf(link.target)]), links: new Set([link]) }
          : null
      })
      .onNodeClick((node) => {
        if (node.kind === 'person') select.current(node.entityId)
      })
      .autoPauseRedraw(false)
      .cooldownTicks(200)
      .onEngineStop(() => {
        const nodeIds = zoomTarget.current
        graph.zoomToFit(500, 60, nodeIds ? (node) => nodeIds.has(node.id) : undefined)
      })

    // A gentle pull to the middle, so a Bidder with no ties stays in view.
    let pulled: Node[] = []
    const gravity = Object.assign(
      (alpha: number) => {
        for (const node of pulled) {
          node.vx = (node.vx ?? 0) - (node.x ?? 0) * 0.06 * alpha
          node.vy = (node.vy ?? 0) - (node.y ?? 0) * 0.06 * alpha
        }
      },
      { initialize: (all: Node[]) => (pulled = all) },
    )
    graph.d3Force('gravity', gravity)
    graph.d3Force('charge')?.strength(-220)
    graph.d3Force('link')?.distance((link: Link) =>
      link.kind === 'bid' ? 160 : link.kind === 'role' ? 55 : 60,
    )
    graph.graphData({ nodes, links })
    graphRef.current = graph

    const resize = new ResizeObserver(() => {
      graph.width(element.clientWidth).height(element.clientHeight)
    })
    resize.observe(element)
    return () => {
      resize.disconnect()
      graph._destructor()
      graphRef.current = null
      element.replaceChildren()
    }
  }, [nodes, links])

  return (
    <div className="graph">
      <figure className="graph__figure">
        <figcaption className="visually-hidden">
          {t('sandbox.tender.graphLabel', {
            bidders: tender.bidders.length,
            persons: personCount,
          })}
        </figcaption>
        <div ref={container} className="graph__canvas sandbox__canvas" />
      </figure>
      <ul className="graph__legend">
        {LEGEND.map(([key, colour, square]) => (
          <li key={key}>
            <span
              className={`graph__swatch${square ? ' sandbox__swatch--square' : ''}`}
              style={{ background: colour }}
              aria-hidden="true"
            />
            {t(`sandbox.legend.${key}`)}
          </li>
        ))}
        {TIE_KINDS.filter((kind) => kinds.has(kind)).map((kind) => (
          <li key={kind}>
            <span
              className={`graph__swatch graph__swatch--line${WEAK_TIES.has(kind) ? ' sandbox__swatch--dashed' : ''}`}
              style={{ background: TIE_COLORS[kind] }}
              aria-hidden="true"
            />
            {t(`sandbox.tie.${kind}`)} ({network.tie_weights[kind].toFixed(2)})
          </li>
        ))}
      </ul>
      <p className="note">{t('sandbox.tender.howTo')}</p>
    </div>
  )
}
