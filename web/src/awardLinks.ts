import type { TFunction } from 'i18next'

/** One Buyer–Supplier pair with a Contract, as GET /api/models/award-links returns it. */
export type AwardLink = {
  buyer_id: string
  supplier_id: string
  contracts: number
  value_without_vat: number | null
  score: number | null // The model's probability of this Award, 0 to 1; low is unexpected
  rank_percentile: number | null
  evidence: Record<string, unknown> | null
}

export type ModelRun = {
  model_version: string | null
  computed_at: string | null
  scored_links: number
  metrics: Record<string, number> | null
}

/** The graph of Buyers and Suppliers, as GET /api/models/award-links returns it. */
export type AwardGraphData = {
  model: ModelRun | null
  buyers: { id: string; name: string; city: string | null }[]
  suppliers: {
    id: string
    name: string
    city: string | null
    may_be_scored: boolean
  }[]
  links: AwardLink[]
}

/** How many of the lowest-scored Award links are marked as the most unexpected. */
export const MOST_UNEXPECTED = 100

/** The pairs the model finds most unexpected: the lowest scores, at most MOST_UNEXPECTED. */
export function mostUnexpected(links: AwardLink[]): Set<AwardLink> {
  return new Set(
    links
      .filter((link) => link.score !== null)
      .sort((a, b) => (a.score ?? 0) - (b.score ?? 0))
      .slice(0, MOST_UNEXPECTED),
  )
}

/** The model's evidence for a pair, in plain sentences; none for a pair without a score. */
export function evidenceSentences(award: AwardLink, t: TFunction): string[] {
  const evidence = award.evidence
  if (!evidence) return []
  const sentences: string[] = []
  const number = (key: string) =>
    typeof evidence[key] === 'number' ? (evidence[key] as number) : null
  const otherBuyers = number('supplier_other_buyers')
  if (otherBuyers !== null)
    sentences.push(t('model.evidence.supplierOtherBuyers', { count: otherBuyers }))
  const otherSuppliers = number('buyer_other_suppliers')
  if (otherSuppliers !== null)
    sentences.push(t('model.evidence.buyerOtherSuppliers', { count: otherSuppliers }))
  const cobid = number('cobid_with_buyer_suppliers')
  if (cobid !== null)
    sentences.push(
      cobid === 0 ? t('model.evidence.noCobid') : t('model.evidence.cobid', { count: cobid }),
    )
  if (evidence.same_city === true) sentences.push(t('model.evidence.sameCity'))
  const direct = number('direct_purchases')
  if (direct) sentences.push(t('model.evidence.directPurchases', { count: direct }))
  const lost = number('lost_tenders_at_buyer')
  if (lost) sentences.push(t('model.evidence.lostTenders', { count: lost }))
  return sentences
}

/** A score as a percentage: "under 1%" rather than a misleading 0%. */
export function scoreText(score: number, t: TFunction, share: (value: number) => string): string {
  return score < 0.01 ? t('model.tip.underOnePercent') : share(score)
}
