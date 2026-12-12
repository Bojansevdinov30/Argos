import type { ReactNode } from 'react'

/** A link to a Tender's page, showing what names it: its subject or notice number. */
export function TenderLink({ id, children }: { id: string; children: ReactNode }) {
  return <a href={`/tenders/${encodeURIComponent(id)}`}>{children}</a>
}
