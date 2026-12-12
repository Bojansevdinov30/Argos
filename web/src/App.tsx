import { Gate } from './Gate.tsx'
import { Header } from './Header.tsx'
import { Shell } from './Shell.tsx'
import { SupplierPage } from './SupplierPage.tsx'
import { TenderPage } from './TenderPage.tsx'

const TENDER_PATH = /^\/tenders\/([^/]+)\/?$/
const SUPPLIER_PATH = /^\/suppliers\/([^/]+)\/?$/

/**
 * The gate at /gate, a Tender at /tenders/{id}, a Supplier at /suppliers/{id}, the shell
 * everywhere else. The server only sends a page other than the gate to a visitor with a
 * session.
 */
export function App() {
  const path = window.location.pathname
  const tenderId = TENDER_PATH.exec(path)?.[1]
  const supplierId = SUPPLIER_PATH.exec(path)?.[1]

  return (
    <>
      <Header />
      {path === '/gate' ? (
        <Gate />
      ) : tenderId ? (
        <TenderPage id={decodeURIComponent(tenderId)} />
      ) : supplierId ? (
        <SupplierPage id={decodeURIComponent(supplierId)} />
      ) : (
        <Shell />
      )}
    </>
  )
}
