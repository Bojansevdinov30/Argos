import ForceGraph from 'force-graph'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useFormat } from './format.ts'
import {
  type AwardGraphData,
  type AwardLink,
  evidenceSentences,
  MOST_UNEXPECTED,
  mostUnexpected,
  scoreText,
} from './awardLinks.ts'

const BUYER_COLOR = '#1d4e89'
const SUPPLIER_COLOR = '#2a9d8f'
const UNEXPECTED_COLOR = '#d9480f'
const LINK_COLOR = 'rgba(74, 85, 99, 0.25)'
const DIMMED = 'rgba(200, 205, 212, 0.25)'
const HIGHLIGHT_LINK = 'rgba(19, 38, 63, 0.85)'

type Kind = 'buyer' | 'supplier'

type Node = {
  id: string // `b:{buyer id}` or `s:{supplier id}`: a Buyer and a Supplier may share an id
  kind: Kind
  entityId: string
  name: string
  city: string | null
  degree: number
  contracts: number
  neighbours: Set<Node>
  links: Set<Link>
  x?: number
  y?: number
  vx?: number
  vy?: number
}

type Link = {
  source: string | Node
  target: string | Node
  award: AwardLink
  unexpected: boolean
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
 * The Buyers and Suppliers as a force-directed graph, linked by their Awards. Hovering over
 * a company names it and lights up its links; hovering over a link names both ends, the
 * Contracts and the model's score; clicking a company opens its page. The table view says
 * the same in text, for screen readers and keyboards.
 */
export function AwardGraph({ data }: { data: AwardGraphData }) {
  const { t } = useTranslation()
  const format = useFormat()
  const container = useRef<HTMLDivElement>(null)
  const graphRef = useRef<ForceGraph<Node, Link> | null>(null)
  const [onlyUnexpected, setOnlyUnexpected] = useState(false)
  const [found, setFound] = useState('')
  const scored = data.links.some((link) => link.score !== null)

  const { nodes, links, byName } = useMemo(() => {
    const unexpected = mostUnexpected(data.links)
    // The most unexpected links, with the other links of the companies at their ends.
    const marked = new Set<string>()
    for (const link of unexpected) marked.add(`b:${link.buyer_id}`).add(`s:${link.supplier_id}`)
    const shown = onlyUnexpected
      ? data.links.filter(
          (link) => marked.has(`b:${link.buyer_id}`) || marked.has(`s:${link.supplier_id}`),
        )
      : data.links
    const nodes = new Map<string, Node>()
    const add = (kind: Kind, entityId: string, name: string, city: string | null) => {
      const id = `${kind === 'buyer' ? 'b' : 's'}:${entityId}`
      nodes.set(id, {
        id,
        kind,
        entityId,
        name,
        city,
        degree: 0,
        contracts: 0,
        neighbours: new Set(),
        links: new Set(),
      })
    }
    for (const buyer of data.buyers) add('buyer', buyer.id, buyer.name, buyer.city)
    for (const supplier of data.suppliers)
      add('supplier', supplier.id, supplier.name, supplier.city)
    const links: Link[] = []
    for (const award of shown) {
      const source = nodes.get(`b:${award.buyer_id}`)
      const target = nodes.get(`s:${award.supplier_id}`)
      if (!source || !target) continue
      const link: Link = {
        source: source.id,
        target: target.id,
        award,
        unexpected: unexpected.has(award),
      }
      links.push(link)
      for (const [end, other] of [
        [source, target],
        [target, source],
      ]) {
        end.degree += 1
        end.contracts += award.contracts
        end.neighbours.add(other)
        end.links.add(link)
      }
    }
    const linked = [...nodes.values()].filter((node) => node.degree > 0)
    const byName = new Map<string, Node>()
    for (const node of linked) byName.set(`${node.name} (${t(`model.kind.${node.kind}`)})`, node)
    return { nodes: linked, links, byName }
  }, [data, onlyUnexpected, t])

  // Strings the canvas callbacks need, kept current without rebuilding the graph.
  const texts = useRef({ t, format })
  useLayoutEffect(() => {
    texts.current = { t, format }
  })

  useEffect(() => {
    const element = container.current
    if (!element) return
    let hovered: { nodes: Set<Node>; links: Set<Link> } | null = null
    let focus: Node | null = null

    const highlight = (node: Node | null, link: Link | null) => {
      if (node)
        hovered = {
          nodes: new Set([node, ...node.neighbours]),
          links: node.links,
        }
      else if (link)
        hovered = {
          nodes: new Set([endOf(link.source), endOf(link.target)]),
          links: new Set([link]),
        }
      else hovered = null
      focus = node
    }

    const nodeLabel = (node: Node) => {
      const { t } = texts.current
      return `<div class="graph-tip"><strong>${escapeHtml(node.name)}</strong><br>${escapeHtml(
        [t(`model.kind.${node.kind}`), node.city].filter(Boolean).join(' · '),
      )}<br>${escapeHtml(
        t(node.kind === 'buyer' ? 'model.tip.suppliers' : 'model.tip.buyers', {
          count: node.degree,
        }),
      )} · ${escapeHtml(t('model.tip.contracts', { count: node.contracts }))}</div>`
    }

    const linkLabel = (link: Link) => {
      const { t, format } = texts.current
      const { award } = link
      const lines = [
        `<strong>${escapeHtml(endOf(link.source).name)}</strong>`,
        `→ <strong>${escapeHtml(endOf(link.target).name)}</strong>`,
        escapeHtml(
          [
            t('model.tip.contracts', { count: award.contracts }),
            award.value_without_vat === null ? null : format.denars(award.value_without_vat),
          ]
            .filter(Boolean)
            .join(' · '),
        ),
      ]
      if (award.score !== null) {
        lines.push(
          escapeHtml(t('model.tip.score', { score: scoreText(award.score, t, format.share) })) +
            (link.unexpected ? ` <em>${escapeHtml(t('model.tip.unexpected'))}</em>` : ''),
        )
        if (award.rank_percentile !== null)
          lines.push(
            escapeHtml(t('model.tip.rank', { percent: format.share(award.rank_percentile / 100) })),
          )
      }
      for (const sentence of evidenceSentences(award, texts.current.t))
        lines.push(escapeHtml(sentence))
      return `<div class="graph-tip">${lines.join('<br>')}</div>`
    }

    const graph = new ForceGraph<Node, Link>(element)
      .width(element.clientWidth)
      .height(element.clientHeight)
      .backgroundColor('#ffffff')
      .nodeId('id')
      .nodeVal((node) => 1 + Math.sqrt(node.degree) * 2)
      .nodeRelSize(2.5)
      .nodeColor((node) =>
        hovered && !hovered.nodes.has(node)
          ? DIMMED
          : node.kind === 'buyer'
            ? BUYER_COLOR
            : SUPPLIER_COLOR,
      )
      .nodeLabel(nodeLabel)
      .nodeCanvasObjectMode(() => 'after')
      .nodeCanvasObject((node, context, scale) => {
        // Names next to the hovered company and its partners, and to the big ones up close.
        const named = hovered
          ? hovered.nodes.has(node)
          : scale > 6 || (scale > 2.5 && node.degree >= 8)
        if (!named || node.x === undefined || node.y === undefined) return
        const size = Math.max(10 / scale, 1.5)
        context.font = `${node === focus ? 600 : 400} ${size}px system-ui, sans-serif`
        context.textAlign = 'center'
        context.textBaseline = 'top'
        const label = node.name.length > 48 ? `${node.name.slice(0, 46)}…` : node.name
        const radius = Math.sqrt(1 + Math.sqrt(node.degree) * 2) * 2.5
        context.lineWidth = size / 4
        context.strokeStyle = 'rgba(255, 255, 255, 0.9)'
        context.strokeText(label, node.x, node.y + radius + 1)
        context.fillStyle = '#1b1f24'
        context.fillText(label, node.x, node.y + radius + 1)
      })
      .linkColor((link) =>
        hovered
          ? hovered.links.has(link)
            ? link.unexpected
              ? UNEXPECTED_COLOR
              : HIGHLIGHT_LINK
            : DIMMED
          : link.unexpected
            ? UNEXPECTED_COLOR
            : LINK_COLOR,
      )
      .linkWidth(
        (link) =>
          (link.unexpected ? 2.5 : 1) *
          (hovered?.links.has(link) ? 1.8 : 1) *
          Math.min(3, 0.6 + Math.log1p(link.award.contracts) * 0.6),
      )
      .linkLabel(linkLabel)
      .linkHoverPrecision(6)
      .onNodeHover((node) => {
        highlight(node, null)
        element.style.cursor = node ? 'pointer' : ''
      })
      .onLinkHover((link) => {
        if (!focus) highlight(null, link)
      })
      .onNodeClick((node) => {
        window.location.assign(
          `/${node.kind === 'buyer' ? 'buyers' : 'suppliers'}/${encodeURIComponent(node.entityId)}`,
        )
      })
      .autoPauseRedraw(false)
      .cooldownTicks(250)
      .onEngineStop(() => graph.zoomToFit(600, 30))

    // A gentle pull to the middle, so the many small groups stay near the big one.
    let pulled: Node[] = []
    const gravity = Object.assign(
      (alpha: number) => {
        for (const node of pulled) {
          node.vx = (node.vx ?? 0) - (node.x ?? 0) * 0.04 * alpha
          node.vy = (node.vy ?? 0) - (node.y ?? 0) * 0.04 * alpha
        }
      },
      { initialize: (all: Node[]) => (pulled = all) },
    )
    graph.d3Force('gravity', gravity)
    graph.d3Force('charge')?.strength(-18)
    graph.d3Force('link')?.distance(18)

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

  const goTo = (name: string) => {
    setFound(name)
    const node = byName.get(name)
    const graph = graphRef.current
    if (!node || !graph || node.x === undefined || node.y === undefined) return
    graph.centerAt(node.x, node.y, 800)
    graph.zoom(6, 800)
  }

  return (
    <div className="graph">
      <div className="graph__controls">
        <label className="graph__find">
          <span>{t('model.find')}</span>
          <input
            type="search"
            list="graph-companies"
            value={found}
            onChange={(event) => goTo(event.target.value)}
            placeholder={t('model.findPlaceholder')}
          />
        </label>
        <datalist id="graph-companies">
          {[...byName.keys()].sort().map((name) => (
            <option key={name}>{name}</option>
          ))}
        </datalist>
        {scored && (
          <label className="graph__toggle">
            <input
              type="checkbox"
              checked={onlyUnexpected}
              onChange={(event) => setOnlyUnexpected(event.target.checked)}
            />
            <span>{t('model.onlyUnexpected', { count: MOST_UNEXPECTED })}</span>
          </label>
        )}
      </div>
      <figure className="graph__figure">
        <figcaption className="visually-hidden">
          {t('model.graphLabel', {
            buyers: data.buyers.length,
            suppliers: data.suppliers.length,
            links: links.length,
          })}
        </figcaption>
        <div ref={container} className="graph__canvas" />
      </figure>
      <ul className="graph__legend">
        <li>
          <span className="graph__swatch" style={{ background: BUYER_COLOR }} aria-hidden="true" />
          {t('model.legend.buyer')}
        </li>
        <li>
          <span
            className="graph__swatch"
            style={{ background: SUPPLIER_COLOR }}
            aria-hidden="true"
          />
          {t('model.legend.supplier')}
        </li>
        {scored && (
          <li>
            <span
              className="graph__swatch graph__swatch--line"
              style={{ background: UNEXPECTED_COLOR }}
              aria-hidden="true"
            />
            {t('model.legend.unexpected', { count: MOST_UNEXPECTED })}
          </li>
        )}
      </ul>
      <p className="note">{t('model.howTo')}</p>
    </div>
  )
}
