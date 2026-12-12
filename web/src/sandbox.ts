// The Institutional sandbox's synthetic network, as /api/sandbox/network returns it.
// Nothing in it is real: every institution, company and person is made up.

export type SandboxSchool = { name: string; year: number }

export type SandboxPerson = {
  id: string
  name: string
  sex: 'f' | 'm'
  birth_year: number
  embg: string
  person_key: string
  city: string
  address: string
  school: SandboxSchool | null
  faculty: SandboxSchool | null
}

export type SandboxOrganisation = {
  id: string
  name: string
  kind: 'buyer' | 'supplier'
  city: string
  sector: SectorName | null
}

export type SandboxRole = {
  person_id: string
  organisation_id: string
  role: RoleName
  source: SourceName
}

export type SandboxTie = {
  a: string // For `parent`, the parent
  b: string
  kind: TieKind
  weight: number
  detail: string | null
  source: SourceName
}

export type SandboxAward = {
  buyer_id: string
  supplier_id: string
  contracts: number
  value_without_vat: number
}

export type SandboxPath = { persons: string[]; ties: TieKind[]; strength: number }

export type Level = 'high' | 'medium' | 'low'

/** Two parties of a Tender whose people are joined by a path of ties. */
export type SandboxConnection = {
  kind: 'buyer_bidder' | 'bidders'
  from_id: string
  to_id: string
  strength: number
  level: Level
  paths: SandboxPath[]
}

export type SandboxTender = {
  id: string
  number: string
  subject: string
  buyer_id: string
  bidders: string[] // The winner first
  winner_id: string
  value_without_vat: number
  published: string
  connections: SandboxConnection[]
}

/** A path picked in the list, lit up on the graph, with the two parties it joins. */
export type Highlight = { path: SandboxPath; fromId: string; toId: string } | null

export type SandboxIndicator = {
  buyer_id: string
  supplier_id: string
  strength: number
  level: Level
  contracts: number
  buyer_contracts: number
  share: number
  paths: SandboxPath[]
}

export type SandboxNamesake = {
  name: string
  buyer_id: string
  supplier_id: string
  buyer_person_id: string
  supplier_person_id: string
}

export type SandboxNetwork = {
  synthetic: true
  tie_weights: Record<TieKind, number>
  max_ties: number
  organisations: SandboxOrganisation[]
  persons: SandboxPerson[]
  roles: SandboxRole[]
  ties: SandboxTie[]
  awards: SandboxAward[]
  tenders: SandboxTender[]
  indicators: SandboxIndicator[]
  namesakes: SandboxNamesake[]
}

export const TIE_KINDS = [
  'parent',
  'spouse',
  'sibling',
  'same_address',
  'school_class',
  'faculty_class',
] as const
export type TieKind = (typeof TIE_KINDS)[number]

export type RoleName =
  | 'head'
  | 'procurement_officer'
  | 'committee_member'
  | 'owner'
  | 'director'
  | 'manager'
  | 'employee'

export type SectorName =
  | 'roads'
  | 'medical'
  | 'construction'
  | 'cleaning'
  | 'it'
  | 'office'
  | 'energy'
  | 'print'
  | 'consulting'
  | 'water'

export type SourceName =
  | 'central_registry'
  | 'employment_agency'
  | 'civil_registry'
  | 'interior_ministry'
  | 'education_ministry'
  | 'anticorruption_register'
  | 'procurement_notice'
  | 'buyer_decision'

// One hue per tie kind, in the validated categorical order (dataviz palette, light mode).
// The colours fall below 3:1 on white, so every kind is also named in the legend and in
// the tooltips, and the list beside the graph says the same in text.
export const TIE_COLORS: Record<TieKind, string> = {
  parent: '#257de0',
  spouse: '#f47230',
  sibling: '#00b894',
  same_address: '#f2a600',
  school_class: '#ee7fac',
  faculty_class: '#008a17',
}

// Weak ties are also dashed, so they are told apart without colour.
export const WEAK_TIES: ReadonlySet<TieKind> = new Set(['school_class', 'faculty_class'])

/** The key one tie between two people goes by, whichever way round it is read. */
export function tieKey(kind: string, a: string, b: string): string {
  return a < b ? `${kind}|${a}|${b}` : `${kind}|${b}|${a}`
}

/** How a step of a path reads from `from` to `to`, as a key of `sandbox.relation`. */
export function relationKey(
  kind: TieKind,
  from: string,
  ties: Map<string, SandboxTie>,
  to: string,
):
  | 'parentOf'
  | 'childOf'
  | 'spouse'
  | 'sibling'
  | 'same_address'
  | 'school_class'
  | 'faculty_class' {
  if (kind !== 'parent') return kind
  return ties.get(tieKey(kind, from, to))?.a === from ? 'parentOf' : 'childOf'
}
