import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  ask,
  type ChatEntry,
  clearChat,
  setAssistantOpen,
  showFocus,
  useAssistant,
} from './assistant.ts'
import mark from './assets/argos-mark.png'
import { useLocation } from './navigation.ts'
import './assistant.css'

/**
 * ARGOS AI: a round button in the corner that opens a chat beside the page, a split screen
 * with the sandbox on one side and the conversation on the other (below it on a phone).
 * Each answer can open a Tender's graph and light up the connection it explains.
 */
export function Assistant() {
  const { t } = useTranslation()
  const { open, entries, pending } = useAssistant()
  const { search } = useLocation()
  const onTender = new URLSearchParams(search).has('tender')
  const [draft, setDraft] = useState('')
  const log = useRef<HTMLOListElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)

  // The page makes room for the panel while it is open.
  useEffect(() => {
    document.documentElement.classList.toggle('assistant-open', open)
    return () => document.documentElement.classList.remove('assistant-open')
  }, [open])

  useEffect(() => {
    if (open) input.current?.focus()
  }, [open])

  // Escape closes the panel and returns to the button that opened it.
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setAssistantOpen(false)
      requestAnimationFrame(() => launcher.current?.focus())
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  useEffect(() => {
    const element = log.current
    if (element) element.scrollTop = element.scrollHeight
  }, [entries.length, pending, open])

  const send = (text: string) => {
    if (!text.trim() || pending) return
    ask(text)
    setDraft('')
  }

  const close = () => {
    setAssistantOpen(false)
    // Back to the button that opened it, once it is drawn again.
    requestAnimationFrame(() => launcher.current?.focus())
  }

  if (!open)
    return (
      <button
        ref={launcher}
        type="button"
        className="assistant-launcher"
        aria-label={t('assistant.open')}
        title={t('assistant.open')}
        onClick={() => setAssistantOpen(true)}
      >
        <SparkIcon />
        <span className="assistant-launcher__label">{t('assistant.short')}</span>
      </button>
    )

  const suggestions = onTender
    ? (['explainThis', 'whyHigh', 'whoLinked'] as const)
    : (['strongest', 'bidders', 'buyers'] as const)

  return (
    <aside className="assistant" aria-labelledby="assistant-title">
      <div className="assistant__head">
        <img src={mark} alt="" width="36" height="36" className="assistant__mark" />
        <div className="assistant__heading">
          <h2 id="assistant-title">{t('assistant.title')}</h2>
          <p>{t('assistant.subtitle')}</p>
        </div>
        {entries.length > 0 && (
          <button type="button" className="assistant__tool" onClick={clearChat}>
            {t('assistant.clear')}
          </button>
        )}
        <button
          type="button"
          className="assistant__tool assistant__close"
          aria-label={t('assistant.close')}
          title={t('assistant.close')}
          onClick={close}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="m4 4 8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      <ol className="assistant__log" ref={log} aria-live="polite" aria-busy={pending}>
        {entries.length === 0 && (
          <li className="assistant__welcome">
            <p>{t('assistant.welcome')}</p>
          </li>
        )}
        {entries.map((entry) => (
          <Entry key={entry.id} entry={entry} />
        ))}
        {pending && (
          <li className="assistant__entry assistant__entry--assistant">
            <span className="visually-hidden">{t('assistant.bot')}: </span>
            <span className="assistant__thinking">
              <span aria-hidden="true" className="assistant__dots">
                <i />
                <i />
                <i />
              </span>
              {t('assistant.thinking')}
            </span>
          </li>
        )}
      </ol>

      {entries.length === 0 && !pending && (
        <div className="assistant__suggestions">
          <p>{t('assistant.try')}</p>
          <ul>
            {suggestions.map((key) => (
              <li key={key}>
                <button type="button" onClick={() => send(t(`assistant.suggestion.${key}`))}>
                  {t(`assistant.suggestion.${key}`)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <form
        className="assistant__composer"
        onSubmit={(event) => {
          event.preventDefault()
          send(draft)
        }}
      >
        <label htmlFor="assistant-input" className="visually-hidden">
          {t('assistant.label')}
        </label>
        <textarea
          id="assistant-input"
          ref={input}
          rows={2}
          value={draft}
          maxLength={2000}
          placeholder={t('assistant.placeholder')}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault()
              send(draft)
            }
          }}
        />
        <button
          type="submit"
          className="assistant__send"
          disabled={pending || !draft.trim()}
          aria-label={t('assistant.send')}
          title={t('assistant.send')}
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M2.5 8h10M8.5 3.5 13 8l-4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </form>
      <p className="assistant__disclaimer">{t('assistant.disclaimer')}</p>
    </aside>
  )
}

function Entry({ entry }: { entry: ChatEntry }) {
  const { t } = useTranslation()
  const mine = entry.role === 'user'
  return (
    <li className={`assistant__entry assistant__entry--${entry.role}`}>
      <span className="visually-hidden">{mine ? t('assistant.you') : t('assistant.bot')}: </span>
      {entry.error ? (
        <p className="assistant__error" role="alert">
          {t(`assistant.error.${entry.error}`)}
        </p>
      ) : mine ? (
        <p>{entry.content}</p>
      ) : (
        <Answer text={entry.content} />
      )}
      {entry.focus && (
        <button
          type="button"
          className="assistant__show"
          onClick={() => entry.focus && showFocus(entry.focus)}
        >
          <GraphIcon />
          {entry.focus.from_id ? t('assistant.showLink') : t('assistant.showTender')}
        </button>
      )}
    </li>
  )
}

/** The model's plain text: paragraphs, "- " lists and **bold**, nothing else. */
function Answer({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let items: string[] = []
  let paragraph: string[] = []
  const endParagraph = () => {
    if (paragraph.length) blocks.push(<p key={blocks.length}>{inline(paragraph.join(' '))}</p>)
    paragraph = []
  }
  const endList = () => {
    if (items.length)
      blocks.push(
        <ul key={blocks.length}>
          {items.map((item, i) => (
            <li key={i}>{inline(item)}</li>
          ))}
        </ul>,
      )
    items = []
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const bullet = /^(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line)
    if (!line) {
      endParagraph()
      endList()
    } else if (bullet) {
      endParagraph()
      items.push(bullet[1])
    } else {
      endList()
      paragraph.push(line.replace(/^#+\s*/, ''))
    }
  }
  endParagraph()
  endList()
  return <div className="assistant__answer">{blocks}</div>
}

function inline(text: string): ReactNode[] {
  return text
    .split(/(\*\*[^*]+\*\*)/g)
    .filter(Boolean)
    .map((part, i) =>
      part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part,
    )
}

function SparkIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="assistant-launcher__icon">
      <path
        d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H11l-4.2 3.6c-.5.4-1.3.1-1.3-.6V16A2.5 2.5 0 0 1 4 13.5z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <path d="M12 6.4l.9 2.2 2.2.9-2.2.9-.9 2.2-.9-2.2-2.2-.9 2.2-.9z" fill="currentColor" />
    </svg>
  )
}

export function GraphIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="assistant__icon">
      <circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <circle cx="8" cy="8" r="2" fill="currentColor" />
    </svg>
  )
}
