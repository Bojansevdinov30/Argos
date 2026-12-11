import { Gate } from './Gate.tsx'
import { Header } from './Header.tsx'
import { Shell } from './Shell.tsx'

/**
 * The gate at /gate, the shell everywhere else. The server only sends a page other
 * than the gate to a visitor with a session.
 */
export function App() {
  const onGate = window.location.pathname === '/gate'

  return (
    <>
      <Header />
      {onGate ? <Gate /> : <Shell />}
    </>
  )
}
