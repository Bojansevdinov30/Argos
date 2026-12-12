import { useTranslation } from 'react-i18next'
import { BuyerLink, type BuyerRef } from './BuyerLink.tsx'
import { SupplierLink, type SupplierRef } from './SupplierLink.tsx'

/** Between the facts on one line of a list's row. */
export const SEPARATOR = ' · '

/** A Buyer as a list names it: with its city, which tells apart Buyers of one name. */
export type ListedBuyer = BuyerRef & { city: string | null }

/** A Supplier or Bidder as a list names it: with its ЕМБС and city. */
export type ListedSupplier = SupplierRef & { embs: string | null; city: string | null }

/** The top of a Buyer's row in a list: its name, linking to its page, and its city. */
export function BuyerSummary({ buyer }: { buyer: ListedBuyer }) {
  return (
    <>
      <h3>
        <BuyerLink buyer={buyer} />
      </h3>
      {buyer.city && <p className="note">{buyer.city}</p>}
    </>
  )
}

/** The top of a Supplier's row in a list: its name, linking to its page, its ЕМБС and city. */
export function SupplierSummary({ supplier }: { supplier: ListedSupplier }) {
  const { t } = useTranslation()
  return (
    <>
      <h3>
        <SupplierLink supplier={supplier} />
      </h3>
      <p className="note">
        {[
          supplier.embs ? t('party.embs', { embs: supplier.embs }) : t('party.noEmbs'),
          supplier.city,
        ]
          .filter(Boolean)
          .join(SEPARATOR)}
      </p>
    </>
  )
}
