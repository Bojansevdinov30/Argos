import { useTranslation } from 'react-i18next'
import type { EvidenceCard } from './Evidence.tsx'
import { Fact } from './Facts.tsx'
import { useFormat } from './format.ts'
import './generated.css'

/** The evidence fields of the generated signals (docs/indicator-catalogue.md, "Generated
 * signals"): stand-ins for data Argos lacks. Each card says so first, in a badge. */
type GeneratedCard = EvidenceCard & {
  generated: true
  lot_number?: number
  lot_subject?: string
  requirement_score?: number
  brand_name_requirements?: number
  unusual_certificates?: number
  bid_days?: number | null
  offer_count?: number | null
  offer_count_is_generated?: boolean
  offer_spread_percent?: number
  regular_bidders?: number
  regular_bidders_absent?: number
  deviation_percent?: number
  price?: number | null
  peer_median_price?: number | null
  peer_count?: number
  name_key_match?: boolean
  name_key?: string | null
  buyer_side_role?: 'contact_person' | 'signer' | null
  supplier_side_role?: 'owner' | 'manager' | null
  pair_contracts?: number
}

/** The badge every generated result and score carries. */
export function GeneratedBadge({ text }: { text?: string }) {
  const { t } = useTranslation()
  return <span className="badge badge--generated">{text ?? t('generated.badge')}</span>
}

/** The title of a generated result: its Lot's number, if it has one, and its name. */
export function GeneratedTitle({ card, indicatorName }: { card: EvidenceCard; indicatorName: string }) {
  const { t } = useTranslation()
  const lot = card as GeneratedCard
  return lot.lot_number === undefined
    ? indicatorName
    : t('singleOffer.title', { number: lot.lot_number, indicator: indicatorName })
}

/** The figures of a generated result, after the badge. Every generated indicator shares it. */
export function GeneratedFigures({ card }: { card: EvidenceCard }) {
  const { t } = useTranslation()
  const format = useFormat()
  const g = card as GeneratedCard
  const facts: [string, string | number][] = []
  const add = (label: string, value: string | number | null | undefined) => {
    if (value !== null && value !== undefined) facts.push([label, value])
  }
  add(t('singleOffer.lotSubject'), g.lot_subject)
  add(t('generated.requirementScore'), g.requirement_score)
  add(t('generated.brandNameRequirements'), g.brand_name_requirements)
  add(t('generated.unusualCertificates'), g.unusual_certificates)
  add(t('generated.bidDays'), g.bid_days)
  add(
    t(g.offer_count_is_generated ? 'generated.offerCountGenerated' : 'generated.offerCount'),
    g.offer_count,
  )
  add(
    t('generated.offerSpread'),
    g.offer_spread_percent === undefined ? undefined : `${format.amount(g.offer_spread_percent)} %`,
  )
  add(t('generated.regularBidders'), g.regular_bidders)
  add(t('generated.regularBiddersAbsent'), g.regular_bidders_absent)
  add(
    t('generated.deviation'),
    g.deviation_percent === undefined ? undefined : format.percent(g.deviation_percent),
  )
  add(t('generated.price'), g.price == null ? null : format.denars(g.price))
  add(
    t('generated.peerMedian'),
    g.peer_median_price == null ? null : format.denars(g.peer_median_price),
  )
  add(t('generated.peerCount'), g.peer_count)
  add(t('generated.nameKey'), g.name_key)
  add(t('generated.buyerSide'), g.buyer_side_role && t(`generated.role.${g.buyer_side_role}`))
  add(
    t('generated.supplierSide'),
    g.supplier_side_role && t(`generated.role.${g.supplier_side_role}`),
  )
  add(t('generated.pairContracts'), g.pair_contracts)

  return (
    <>
      <p>
        <GeneratedBadge />
      </p>
      <dl className="facts">
        {facts.map(([label, value]) => (
          <Fact key={label} label={label}>
            {value}
          </Fact>
        ))}
      </dl>
    </>
  )
}
