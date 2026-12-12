import { useTranslation } from 'react-i18next'

// The Procedure Types and contract types the catalogues name; any other code shows as is.
const PROCEDURE_TYPES = [
  'Open',
  'Restricted',
  'ProcedureForTalkingWithPreviousAnnouncement',
  'CompetitiveDialogue',
  'BidForChoosingIdealSolution',
  'ProcedureForTalkingWithoutPreviousAnnouncement',
  'QualificationSystem',
  'ProcedureWithoutPreviousAnnouncement',
  'LowEstimatedValueProcedure',
  'SimplifiedOpenProcedure',
  'ConcurrentNegotiation',
  'InovationalPartnership',
  'SpecialServices',
  'LowEstimatedValueProcedureEMarket',
] as const
const CONTRACT_TYPES = ['Goods', 'Services', 'Works'] as const
/** Every Scheme Family, as the API codes them, in the catalogue's order. */
export const SCHEME_FAMILIES = [
  'restrictive_specification',
  'collusion',
  'connected_supplier',
  'price_anomaly',
  'procedural_abuse',
] as const

/** The names of Procedure Types, contract types and Scheme Families, as the API codes them,
 * in the visitor's language. */
export function useTypeNames() {
  const { t } = useTranslation()

  /** A Procedure Type's name, e.g. "Open procedure" for Open. */
  function procedureType(code: string): string {
    const known = PROCEDURE_TYPES.find((type) => type === code)
    return known ? t(`procedureType.${known}`) : code
  }

  /** A contract type's name: Goods, Services or Works. */
  function contractType(code: string): string {
    const known = CONTRACT_TYPES.find((type) => type === code)
    return known ? t(`contractType.${known}`) : code
  }

  /** A Scheme Family's name, e.g. "Procedural Abuse" for procedural_abuse. */
  function schemeFamily(code: string): string {
    const known = SCHEME_FAMILIES.find((family) => family === code)
    return known ? t(`schemeFamily.${known}`) : code
  }

  return { procedureType, contractType, schemeFamily }
}
