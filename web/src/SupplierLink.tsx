import { useTranslation } from 'react-i18next'

/** A Supplier or Bidder as the API names it in a Tender. */
export type SupplierRef = {
  id: string
  name: string
  is_sole_trader: boolean
  is_foreign: boolean
}

/** The address of a Supplier's page. */
function supplierPath(id: string): string {
  return `/suppliers/${encodeURIComponent(id)}`
}

/** A link to a Supplier's or Bidder's page, marked when it is a Sole Trader or foreign. */
export function SupplierLink({ supplier }: { supplier: SupplierRef }) {
  return (
    <span className="party">
      <a href={supplierPath(supplier.id)}>{supplier.name}</a>
      <SupplierMarks isSoleTrader={supplier.is_sole_trader} isForeign={supplier.is_foreign} />
    </span>
  )
}

/** "Sole Trader" and "foreign", where they apply. */
export function SupplierMarks({
  isSoleTrader,
  isForeign,
}: {
  isSoleTrader: boolean
  isForeign: boolean
}) {
  const { t } = useTranslation()
  return (
    <>
      {isSoleTrader && <span className="mark">{t('party.soleTrader')}</span>}
      {isForeign && <span className="mark">{t('party.foreign')}</span>}
    </>
  )
}
