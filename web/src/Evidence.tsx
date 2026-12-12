import type { ComponentType } from 'react'
import { SnapshotFacts } from './Facts.tsx'

/** A text in each language, as the API renders it from the indicator catalogue. Albanian
 * may lag: then it is null and Macedonian is shown. */
export type Texts = { mk: string; en: string; sq: string | null }

/** Where a figure was read: the e-nabavki page, and the snapshot that proves it. */
export type Source = {
  portal_url: string
  snapshot_id: number
  fetched_at: string
  content_hash: string
}

/** One Risk Indicator result with its evidence card, as the API returns it: the fields every
 * card has, then the indicator's own, which its view (`IndicatorView`) reads. */
export type EvidenceCard = {
  indicator_id: string
  indicator_name: Texts
  family: string
  level: string
  subject_key: string
  state: 'triggered' | 'not_triggered' | 'no_data'
  coverage: 'data' | 'no_data'
  no_data_reason: string | null
  value: number | null
  sentence: Texts
  source: Source
  [field: string]: unknown
}

/** How the evidence card shows one indicator's own fields: its title, and its figures.
 * Each indicator with fields of its own has a view in a module of its own. */
export type IndicatorView = {
  Title: ComponentType<{ card: EvidenceCard; indicatorName: string }>
  Figures: ComponentType<{ card: EvidenceCard }>
}

/** A link to the page a figure was read from, and its snapshot's date and hash. */
export function SourceFacts({ source, linkText }: { source: Source; linkText: string }) {
  return (
    <>
      <p>
        <a href={source.portal_url} target="_blank" rel="noopener noreferrer">
          {linkText}
        </a>
      </p>
      <SnapshotFacts fetchedAt={source.fetched_at} contentHash={source.content_hash} />
    </>
  )
}
