// The error screen and the background-error notice. Loaded on demand (only after an error), to keep the main bundle small.
import { useState } from 'react'
import { ISSUES_URL, formatReport, useErrors, type ErrorEntry } from './errorLog'

export const currentPage = () => (typeof window !== 'undefined' ? window.location.hash || '/' : '/')

/** Copy text to the clipboard. Resolves false when the browser refuses (the details stay visible to copy by hand). */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    /* permission denied or insecure context */
  }
  return false
}

export function ErrorScreen(props: { entry: ErrorEntry | null; report: string; onReload: () => void; onHome: () => void }) {
  const [copied, setCopied] = useState<'idle' | 'ok' | 'failed'>('idle')
  return (
    <div className="container error-screen" role="alert">
      <h1>Something went wrong</h1>
      <p className="muted">
        The page hit an error it could not recover from. Reloading usually fixes it. Your Gemini key, if you added one, is
        cleared by a reload; nothing was sent anywhere.
      </p>
      <div className="error-actions">
        <button type="button" className="pill pill-primary" onClick={props.onReload}>
          Reload
        </button>
        <button type="button" className="pill pill-ghost" onClick={props.onHome}>
          Go home
        </button>
        <button
          type="button"
          className="pill pill-ghost"
          onClick={() => {
            void copyText(props.report).then((ok) => setCopied(ok ? 'ok' : 'failed'))
          }}
        >
          {copied === 'ok' ? 'Copied' : 'Copy error details'}
        </button>
      </div>
      <p className="muted small" role="status">
        {copied === 'failed' ? 'Could not copy automatically: select the text below and copy it. ' : ''}
        To report it, paste the details into a{' '}
        <a href={ISSUES_URL} target="_blank" rel="noopener noreferrer">
          new GitHub issue
        </a>
        . They hold the error only: no key and no text you typed.
      </p>
      <details>
        <summary>Error details{props.entry ? `: ${props.entry.name}` : ''}</summary>
        <pre className="error-details">{props.report}</pre>
      </details>
    </div>
  )
}

/** Small, non-blocking notice for errors that did not break the page (uncaught errors, failed promises). */
export function ErrorNotice() {
  const errors = useErrors()
  const background = errors.filter((e) => e.kind !== 'render')
  const [seen, setSeen] = useState(0)
  const [copied, setCopied] = useState(false)
  const lastId = background.length ? background[background.length - 1]!.id : 0
  if (lastId <= seen) return null
  return (
    <div className="error-notice" role="status">
      <span>Something went wrong in the background. The page may still work.</span>{' '}
      <button
        type="button"
        className="link-btn"
        onClick={() => {
          void copyText(formatReport(errors, currentPage())).then(setCopied)
        }}
      >
        {copied ? 'Copied' : 'Copy details'}
      </button>{' '}
      <button
        type="button"
        className="link-btn"
        aria-label="Dismiss"
        onClick={() => {
          setSeen(lastId)
          setCopied(false)
        }}
      >
        ✕
      </button>
    </div>
  )
}
