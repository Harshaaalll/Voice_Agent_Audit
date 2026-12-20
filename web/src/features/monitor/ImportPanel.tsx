import { useId, useRef, useState } from 'react'
import { MAX_CALLS, MAX_INPUT_BYTES, TEXT_FORMAT_HELP } from './parser'
import type { ParseResult } from './types'

const PASTE_HINT = `Call: demo-001
Date: 2026-12-18T10:30:00+05:30
Agent: Hello, this is Priya from Sunrise Finance about your loan account. Am I speaking with Arjun?
Customer: Yes, speaking.
---
Agent: …`

export interface ImportPanelProps {
  onText: (text: string, origin: string) => void
  onSample: () => void
  onFileError: (message: string) => void
  busy: boolean
  lastParse: ParseResult | null
  lastOrigin: string | null
  loadedCount: number
}

export function ImportPanel({ onText, onSample, onFileError, busy, lastParse, lastOrigin, loadedCount }: ImportPanelProps) {
  const [text, setText] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const ids = { paste: useId(), file: useId(), status: useId() }

  const onFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    if (file.size > MAX_INPUT_BYTES) {
      onFileError(`"${file.name}" is ${(file.size / 1024 / 1024).toFixed(1)} MB; the limit is ${MAX_INPUT_BYTES / 1024 / 1024} MB.`)
      return
    }
    const reader = new FileReader()
    reader.onload = () => onText(typeof reader.result === 'string' ? reader.result : '', file.name)
    reader.onerror = () => onFileError(`Could not read "${file.name}".`)
    reader.readAsText(file)
  }

  const errors = lastParse?.errors ?? []
  return (
    <section className="card mon-import" aria-labelledby={`${ids.paste}-h`}>
      <h2 className="card-title" id={`${ids.paste}-h`}>
        1 · Import calls
      </h2>
      <div className="mon-import-grid">
        <div className="stack">
          <p className="subtle">
            JSON array, JSONL (one call per line) or plain text. Read in your browser only; nothing is uploaded. Up to {MAX_INPUT_BYTES / 1024 / 1024} MB and{' '}
            {MAX_CALLS.toLocaleString('en-IN')} calls.
          </p>
          <div className="row">
            <button type="button" className="pill pill-sm" onClick={() => fileRef.current?.click()} disabled={busy}>
              Choose file…
            </button>
            <input
              ref={fileRef}
              id={ids.file}
              hidden
              tabIndex={-1}
              aria-label="Transcript file"
              type="file"
              accept=".json,.jsonl,.txt,application/json,text/plain"
              onChange={onFile}
            />
            <button type="button" className="pill pill-sm pill-primary" onClick={onSample} disabled={busy}>
              Load sample calls
            </button>
          </div>
          <p className="subtle">Sample calls: 42 fictional Sunrise Finance calls over one week, made by the built-in simulator with some bot flaws switched on.</p>
        </div>
        <div className="stack">
          <label className="label-row" htmlFor={ids.paste}>
            Or paste transcripts
          </label>
          <textarea
            id={ids.paste}
            className="input mon-paste"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={PASTE_HINT}
            spellCheck={false}
            aria-describedby={`${ids.paste}-help ${ids.status}`}
          />
          <ul id={`${ids.paste}-help`} className="subtle mon-format-help">
            {TEXT_FORMAT_HELP.map((l) => (
              <li key={l}>{l}</li>
            ))}
            <li>JSON, JSON array or JSONL (one call per line) also work.</li>
          </ul>
          <button type="button" className="pill pill-sm" onClick={() => onText(text, 'pasted text')} disabled={busy || !text.trim()}>
            Import pasted text
          </button>
        </div>
      </div>
      <div id={ids.status} role="status" aria-live="polite" className="mon-import-status">
        {lastParse && (
          <p>
            <span className={lastParse.calls.length ? 'badge badge-ok' : 'badge badge-bad'}>
              {lastParse.calls.length} call{lastParse.calls.length === 1 ? '' : 's'} read
            </span>{' '}
            from {lastOrigin ?? 'input'}
            {lastParse.format !== 'empty' ? ` (${lastParse.format.toUpperCase()})` : ''}
            {errors.length > 0 ? ` · ${errors.length} problem${errors.length === 1 ? '' : 's'}` : ''}
            {lastParse.truncated ? ' · input was cut at a limit' : ''}. {loadedCount} call{loadedCount === 1 ? '' : 's'} loaded.
          </p>
        )}
      </div>
      {errors.length > 0 && (
        <details className="mon-details" open={lastParse?.calls.length === 0}>
          <summary>Show problems ({errors.length})</summary>
          <ul className="mon-errors">
            {errors.map((e, i) => (
              <li key={i}>{e.message}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
