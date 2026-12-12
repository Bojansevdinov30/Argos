import { useEffect, useState } from 'react'

/** What a page has of the data it asked the JSON API for. */
export type Loading<T> =
  | { status: 'loading' }
  | { status: 'notFound' }
  | { status: 'failed' }
  | { status: 'loaded'; data: T }

/** GET a path of the JSON API, e.g. `/api/tenders/{id}`. */
export function useApi<T>(path: string): Loading<T> {
  const [state, setState] = useState<Loading<T>>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    void load<T>(path, controller.signal).then((next) => {
      if (next) setState(next)
    })
    return () => controller.abort()
  }, [path])

  return state
}

/** Fetch the path. Undefined when the request was abandoned or the visitor sent away. */
async function load<T>(path: string, signal: AbortSignal): Promise<Loading<T> | undefined> {
  try {
    const response = await fetch(path, { signal })
    if (response.status === 401) {
      // The session ended: back through the gate, then back here.
      const here = window.location.pathname + window.location.search
      window.location.assign(`/gate?next=${encodeURIComponent(here)}`)
      return undefined
    }
    if (response.status === 404) return { status: 'notFound' }
    if (!response.ok) return { status: 'failed' }
    return { status: 'loaded', data: (await response.json()) as T }
  } catch {
    return signal.aborted ? undefined : { status: 'failed' }
  }
}
