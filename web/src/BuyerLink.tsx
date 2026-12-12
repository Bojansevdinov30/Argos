/** A Buyer as the API names it in a Tender or a Contract. */
export type BuyerRef = { id: string; name: string }

/** A link to a Buyer's page. */
export function BuyerLink({ buyer }: { buyer: BuyerRef }) {
  return <a href={`/buyers/${encodeURIComponent(buyer.id)}`}>{buyer.name}</a>
}
