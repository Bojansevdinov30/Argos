import { Assistant } from './Assistant.tsx'
import { BuyerPage } from './BuyerPage.tsx'
import { SANDBOX_ONLY } from './features.ts'
import { Header } from './Header.tsx'
import { HomePage } from './HomePage.tsx'
import { ModelPage } from './ModelPage.tsx'
import { useLocation } from './navigation.ts'
import { SandboxPage } from './SandboxPage.tsx'
import { SearchPage } from './SearchPage.tsx'
import { SupplierPage } from './SupplierPage.tsx'
import { TenderPage } from './TenderPage.tsx'

const TENDER_PATH = /^\/tenders\/([^/]+)\/?$/
const SUPPLIER_PATH = /^\/suppliers\/([^/]+)\/?$/
const BUYER_PATH = /^\/buyers\/([^/]+)\/?$/
const SEARCH_PATH = /^\/search\/?$/
const MODEL_PATH = /^\/model\/?$/
const SANDBOX_PATH = /^\/sandbox\/?$/

/**
 * A Tender at /tenders/{id}, a Supplier at /suppliers/{id}, a Buyer at
 * /buyers/{id} (for the period in its query string), search results at /search?q=, the
 * graph of Awards with the experimental model's scores at /model, the synthetic network of
 * people at /sandbox, the home page with the
 * ranked lists everywhere else. While the demo shows only the sandbox (`SANDBOX_ONLY`),
 * every address opens it. The sandbox carries the ARGOS AI assistant, which moves between its
 * screens without a reload.
 */
export function App() {
  const { pathname: path, search } = useLocation()
  if (SANDBOX_ONLY) {
    return (
      <>
        <Header />
        <SandboxPage search={search} />
        <Assistant />
      </>
    )
  }
  const tenderId = TENDER_PATH.exec(path)?.[1]
  const supplierId = SUPPLIER_PATH.exec(path)?.[1]
  const buyerId = BUYER_PATH.exec(path)?.[1]
  const onSearch = SEARCH_PATH.test(path)
  const onModel = MODEL_PATH.test(path)
  const onSandbox = SANDBOX_PATH.test(path)
  const searchQuery = onSearch ? (new URLSearchParams(search).get('q') ?? '') : ''

  return (
    <>
      <Header searchQuery={searchQuery} />
      {onSearch ? (
        <SearchPage query={searchQuery} />
      ) : onModel ? (
        <ModelPage search={search} />
      ) : onSandbox ? (
        <>
          <SandboxPage search={search} />
          <Assistant />
        </>
      ) : tenderId ? (
        <TenderPage id={decodeURIComponent(tenderId)} />
      ) : supplierId ? (
        <SupplierPage id={decodeURIComponent(supplierId)} />
      ) : buyerId ? (
        <BuyerPage id={decodeURIComponent(buyerId)} search={search} />
      ) : (
        <HomePage search={search} />
      )}
    </>
  )
}
