import { useSyncExternalStore } from 'react'
import i18n from 'i18next'
import { navigate } from './navigation.ts'

// The ARGOS AI assistant's state: whether its panel is open, the chat so far, and the part
// of the graph its last answer is about. It lasts the browser tab's session, so the chat
// survives the sandbox's ordinary links, which reload the page.

/** A Tender's graph to open, with the pair of parties whose paths to light up. */
export type ChatFocus = { tender_id: string; from_id: string | null; to_id: string | null }

export type ChatEntry = {
  id: number
  role: 'user' | 'assistant'
  content: string
  focus?: ChatFocus | null
  error?: 'unconfigured' | 'failed'
}

type State = {
  open: boolean
  entries: ChatEntry[]
  pending: boolean
  focus: ChatFocus | null
}

const STORAGE_KEY = 'argos.assistant'

function restore(): State {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null') as Partial<State> | null
    if (saved && Array.isArray(saved.entries))
      return {
        open: Boolean(saved.open),
        entries: saved.entries,
        pending: false,
        focus: saved.focus ?? null,
      }
  } catch {
    // Storage can be blocked or hold something else: then the chat starts empty.
  }
  return { open: false, entries: [], pending: false, focus: null }
}

let state: State = restore()
const listeners = new Set<() => void>()

function update(next: Partial<State>): void {
  state = { ...state, ...next }
  try {
    const { open, entries, focus } = state
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ open, entries, focus }))
  } catch {
    // The chat then lasts until the page is left.
  }
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useAssistant(): State {
  return useSyncExternalStore(subscribe, () => state)
}

export function setAssistantOpen(open: boolean): void {
  update({ open })
}

export function clearChat(): void {
  update({ entries: [], focus: null })
}

let nextId = Date.now()

function add(entry: Omit<ChatEntry, 'id'>): void {
  update({ entries: [...state.entries, { ...entry, id: nextId++ }] })
}

/** Open the Tender's graph the answer is about and light up its pair. */
export function showFocus(focus: ChatFocus): void {
  update({ focus })
  const params = new URLSearchParams(window.location.search)
  if (window.location.pathname.startsWith('/sandbox') && params.get('tender') === focus.tender_id)
    return
  navigate(`/sandbox?tender=${encodeURIComponent(focus.tender_id)}`)
}

type Reply = { answer: string; focus: ChatFocus | null }

async function request(path: string, body: object): Promise<void> {
  update({ pending: true })
  try {
    const response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ language: i18n.resolvedLanguage ?? 'mk', ...body }),
    })
    if (!response.ok) {
      add({ role: 'assistant', content: '', error: response.status === 503 ? 'unconfigured' : 'failed' })
      return
    }
    const reply = (await response.json()) as Reply
    add({ role: 'assistant', content: reply.answer, focus: reply.focus })
    if (reply.focus) showFocus(reply.focus)
  } catch {
    add({ role: 'assistant', content: '', error: 'failed' })
  } finally {
    update({ pending: false })
  }
}

/** Ask the assistant a question, with the sandbox screen the visitor is on. */
export function ask(question: string): void {
  const text = question.trim()
  if (!text || state.pending) return
  add({ role: 'user', content: text })
  const params = new URLSearchParams(window.location.search)
  const messages = state.entries
    .filter((entry) => !entry.error && entry.content)
    .map(({ role, content }) => ({ role, content }))
  void request('/api/assistant/chat', {
    messages,
    tender_id: params.get('tender'),
    company_id: params.get('company'),
  })
}

/** Open the chat and have the assistant explain one sandbox Tender. */
export function explainTender(tenderId: string, label: string): void {
  if (state.pending) {
    update({ open: true })
    return
  }
  update({ open: true })
  add({ role: 'user', content: label })
  void request(`/api/assistant/tenders/${encodeURIComponent(tenderId)}/explain`, {})
}
