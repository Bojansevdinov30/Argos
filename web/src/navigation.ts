import { useSyncExternalStore } from 'react'

// Moving between sandbox screens without reloading the page, so the assistant's chat stays
// open while it opens a Tender's graph. Ordinary links still reload; Back and Forward work
// for both.

const NAVIGATE = 'argos:navigate'

function subscribe(onChange: () => void): () => void {
  window.addEventListener('popstate', onChange)
  window.addEventListener(NAVIGATE, onChange)
  return () => {
    window.removeEventListener('popstate', onChange)
    window.removeEventListener(NAVIGATE, onChange)
  }
}

const current = () => `${window.location.pathname}${window.location.search}`

/** The address's path and query, kept current as the app navigates. */
export function useLocation(): { pathname: string; search: string } {
  const href = useSyncExternalStore(subscribe, current)
  const url = new URL(href, window.location.origin)
  return { pathname: url.pathname, search: url.search }
}

/** Go to an address of the app without reloading it. */
export function navigate(href: string): void {
  if (href === current()) return
  window.history.pushState(null, '', href)
  window.dispatchEvent(new Event(NAVIGATE))
  window.scrollTo({ top: 0 })
}
