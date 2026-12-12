import { BuyerPage } from './BuyerPage.tsx'
import { Gate } from './Gate.tsx'
import { Header } from './Header.tsx'
import { HomePage } from './HomePage.tsx'
import { SearchPage } from './SearchPage.tsx'
import { SupplierPage } from './SupplierPage.tsx'
import { TenderPage } from './TenderPage.tsx'

const TENDER_PATH = /^\/tenders\/([^/]+)\/?$/
const SUPPLIER_PATH = /^\/suppliers\/([^/]+)\/?$/
const BUYER_PATH = /^\/buyers\/([^/]+)\/?$/
const SEARCH_PATH = /^\/search\/?$/

/**
 * The gate at /gate, a Tender at /tenders/{id}, a Supplier at /suppliers/{id}, a Buyer at
 * /buyers/{id} (for the period in its query string), search results at /search?q=, the
 * home page with the ranked lists everywhere else. The server only sends a page other than
 * the gate to a visitor with a session.
 */
export function App() {
  const path = window.location.pathname
  const tenderId = TENDER_PATH.exec(path)?.[1]
  const supplierId = SUPPLIER_PATH.exec(path)?.[1]
  const buyerId = BUYER_PATH.exec(path)?.[1]
  const onGate = path === '/gate'
  const onSearch = SEARCH_PATH.test(path)
  const searchQuery = onSearch ? (new URLSearchParams(window.location.search).get('q') ?? '') : ''

  return (
    <>
      <Header searchQuery={onGate ? undefined : searchQuery} />
      {onGate ? (
        <Gate />
      ) : onSearch ? (
        <SearchPage query={searchQuery} />
      ) : tenderId ? (
        <TenderPage id={decodeURIComponent(tenderId)} />
      ) : supplierId ? (
        <SupplierPage id={decodeURIComponent(supplierId)} />
      ) : buyerId ? (
        <BuyerPage id={decodeURIComponent(buyerId)} search={window.location.search} />
      ) : (
        <HomePage search={window.location.search} />
      )}
    </>
  )
}
