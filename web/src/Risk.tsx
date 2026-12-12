import { useTranslation } from 'react-i18next'
import { type EvidenceCard, type IndicatorView, SourceFacts } from './Evidence.tsx'
import { Fact } from './Facts.tsx'
import { GeneratedBadge, GeneratedFigures, GeneratedTitle } from './GeneratedEvidence.tsx'
import { GENERATED_FAMILIES } from './generatedFamilies.ts'
import { useFormat } from './format.ts'
import { useInLanguage } from './inLanguage.ts'
import {
  LargeAnnexIncreaseFigures,
  LargeAnnexIncreaseTitle,
} from './LargeAnnexIncreaseEvidence.tsx'
import {
  RepeatedSingleBidderFigures,
  RepeatedSingleBidderTitle,
} from './RepeatedSingleBidderEvidence.tsx'
import { SingleOfferFigures, SingleOfferTitle } from './SingleOfferEvidence.tsx'
import { useTypeNames } from './typeNames.ts'

/** A Risk Score from 0 to 100, null for no data (never 0), with its coverage from 0 to 1. */
type Score = { score: number | null; coverage: number }

/** A subject's Risk Scores, as the API returns them: every Scheme Family and the composite. */
export type RiskScores = {
  families: (Score & { family: string })[]
  composite: Score
  weights_version: number
  run_id: number | null
}

// Every generated signal (docs/indicator-catalogue.md, "Generated signals") shares one view.
const GENERATED_VIEW: IndicatorView = { Title: GeneratedTitle, Figures: GeneratedFigures }

/** Each indicator's view of its own evidence fields, by its ID: a new indicator with fields
 * of its own adds its module and one line here. One without a view shows its name and the
 * fields every card has. */
const VIEWS: Partial<Record<string, IndicatorView>> = {
  single_offer: { Title: SingleOfferTitle, Figures: SingleOfferFigures },
  large_annex_increase: { Title: LargeAnnexIncreaseTitle, Figures: LargeAnnexIncreaseFigures },
  repeated_single_bidder: {
    Title: RepeatedSingleBidderTitle,
    Figures: RepeatedSingleBidderFigures,
  },
  generated_restrictive_requirements: GENERATED_VIEW,
  generated_tight_offer_spread: GENERATED_VIEW,
  generated_bidders_stayed_away: GENERATED_VIEW,
  generated_price_deviation: GENERATED_VIEW,
  generated_possible_link: GENERATED_VIEW,
}

/** The Risk Scores of a subject: the composite and each Scheme Family, each with its
 * coverage. A family without data says so in words, never as 0. */
export function RiskScoresSection({ scores }: { scores: RiskScores }) {
  const { t } = useTranslation()
  const names = useTypeNames()

  return (
    <section className="page__section" aria-labelledby="risk-scores">
      <h2 id="risk-scores">{t('risk.scores')}</h2>
      <p className="note">{t('risk.scoresNote')}</p>
      <dl className="facts scores">
        <Fact label={t('risk.composite')}>
          <ScoreText score={scores.composite} />
        </Fact>
        {scores.families.map((family) => {
          const generated = GENERATED_FAMILIES.has(family.family)
          return (
            <Fact key={family.family} label={names.schemeFamily(family.family)}>
              <ScoreText score={family} />
              {generated && family.score !== null && (
                <span className="facts__line">
                  <GeneratedBadge text={t('generated.includes')} />
                </span>
              )}
            </Fact>
          )
        })}
      </dl>
    </section>
  )
}

/** A score, or "no data" in words, never 0; above its coverage. */
export function ScoreText({ score }: { score: Score }) {
  const { t } = useTranslation()
  const format = useFormat()
  return (
    <>
      <span className="facts__line scores__score">
        {score.score === null
          ? t('risk.noData')
          : t('risk.score', { score: Math.round(score.score) })}
      </span>
      {score.score !== null && <Meter score={score.score} />}
      <span className="facts__line facts__line--quiet">
        {t('risk.coverage', { coverage: format.share(score.coverage) })}
      </span>
    </>
  )
}

/** A score's share of 100 as a bar, in the colour of its band: below 34, 34 to 66, 67 up.
 * Only a picture of the figure beside it, so screen readers skip it. */
function Meter({ score }: { score: number }) {
  const band = score >= 67 ? 'high' : score >= 34 ? 'mid' : 'low'
  return (
    <span className={`meter meter--${band}`} aria-hidden="true">
      <span className="meter__fill" style={{ width: `${Math.max(2, Math.min(100, score))}%` }} />
    </span>
  )
}

/** A list of Risk Indicator results, each opening its evidence card. By default, those of
 * the page's subject; a page with another list (such as a Tender's results about its
 * Buyer–Supplier pairs) gives it its own id, heading, note and text for an empty list. */
export function IndicatorResults({
  results,
  id = 'risk-results',
  heading,
  note,
  empty,
}: {
  results: EvidenceCard[]
  id?: string
  heading?: string
  note?: string
  empty?: string
}) {
  const { t } = useTranslation()
  return (
    <section className="page__section" aria-labelledby={id}>
      <h2 id={id}>{heading ?? t('risk.results', { total: results.length })}</h2>
      {note && <p className="note">{note}</p>}
      {results.length === 0 ? (
        <p>{empty ?? t('risk.noResults')}</p>
      ) : (
        <ol className="cards">
          {results.map((result) => (
            <li key={`${result.indicator_id}-${result.subject_key}`} className="card">
              <ResultCard result={result} />
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

/** One result: its title and state, opening its evidence card as a disclosure panel. */
function ResultCard({ result }: { result: EvidenceCard }) {
  const { t } = useTranslation()
  const inLanguage = useInLanguage()
  const view = VIEWS[result.indicator_id]
  const indicatorName = inLanguage(result.indicator_name)

  return (
    <details className="evidence">
      <summary>
        <span className="evidence__title">
          {view ? <view.Title card={result} indicatorName={indicatorName} /> : indicatorName}
        </span>
        <span className={`evidence__state evidence__state--${result.state}`}>
          {t(`risk.state.${result.state}`)}
        </span>
      </summary>
      <div className="evidence__card">
        <p>{inLanguage(result.sentence)}</p>
        <dl className="facts">
          <Fact label={t('risk.coverageFlag')}>
            {result.coverage === 'data' ? t('risk.hasData') : t('risk.hasNoData')}
          </Fact>
        </dl>
        <SourceFacts source={result.source} linkText={t('risk.sourceLink')} />
        {view && <view.Figures card={result} />}
      </div>
    </details>
  )
}
