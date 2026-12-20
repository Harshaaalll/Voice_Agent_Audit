import { useEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { GeminiError, geminiJson } from '../../engine'
import { getKey, maskKey, setKey, useHasKey } from '../../app/keyStore'
import { useReduce } from '../../ui/motion'

type TestState = { kind: 'idle' } | { kind: 'testing' } | { kind: 'ok' } | { kind: 'fail'; message: string }

/** Plain-words message for a failed key test (DESIGN §6.7). Never includes the key. */
export function keyErrorMessage(e: unknown): string {
  if (e instanceof GeminiError) {
    if (e.kind === 'http') {
      if (/HTTP 429/.test(e.message)) return 'Google says slow down. Wait a minute or stay in simulated mode.'
      if (/HTTP 40[013]/.test(e.message)) return `Google rejected this key. Check it and try again. (${e.message})`
      return `Gemini answered with an error. (${e.message})`
    }
    if (e.kind === 'network') return "Couldn't reach Google. Check your connection or ad-blocker."
    if (e.kind === 'timeout') return 'Google did not answer in time. Try again.'
    if (e.kind === 'no_key') return 'Paste a key first.'
    return 'Gemini answered, but not in the expected format.'
  }
  return 'Something went wrong. Your key was not saved anywhere.'
}

export function SettingsDrawer(props: {
  open: boolean
  onClose: () => void
  reduceMotion: boolean
  onReduceMotion: (on: boolean) => void
  onClearData: () => void
}) {
  const reduce = useReduce()
  const live = useHasKey()
  const [draft, setDraft] = useState('')
  const [show, setShow] = useState(false)
  const [test, setTest] = useState<TestState>({ kind: 'idle' })
  const ref = useRef<HTMLDivElement>(null)
  const opener = useRef<Element | null>(null)
  const keyInput = useRef<HTMLInputElement>(null)

  // Closing the drawer wipes the typed (untested) key from state and from the DOM input.
  useEffect(() => {
    if (props.open) return
    setDraft('')
    setShow(false)
  }, [props.open])
  useEffect(
    () => () => {
      if (keyInput.current) keyInput.current.value = ''
    },
    [],
  )

  useEffect(() => {
    if (!props.open) return
    opener.current = typeof document !== 'undefined' ? document.activeElement : null
    ref.current?.querySelector<HTMLElement>('button, input')?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault() // handled here: page-level Esc handlers (e.g. Monitor drill-down) must not also act
        props.onClose()
      }
      if (e.key === 'Tab' && ref.current) {
        const f = Array.from(ref.current.querySelectorAll<HTMLElement>('button:not([disabled]), input, [href]'))
        if (!f.length) return
        const first = f[0]!
        const last = f[f.length - 1]!
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault()
          last.focus()
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault()
          first.focus()
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      ;(opener.current as HTMLElement | null)?.focus?.()
    }
  }, [props.open]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!props.open) return null

  async function testAndUse() {
    const k = draft.trim()
    if (!k) return
    setTest({ kind: 'testing' })
    try {
      await geminiJson<{ ok: boolean }>('Reply with {"ok": true}.', { type: 'OBJECT', properties: { ok: { type: 'BOOLEAN' } }, required: ['ok'] }, { apiKey: k, timeoutMs: 12_000 })
      setKey(k)
      setDraft('')
      if (keyInput.current) keyInput.current.value = ''
      setTest({ kind: 'ok' })
    } catch (e) {
      setTest({ kind: 'fail', message: keyErrorMessage(e) })
    }
  }

  return (
    <>
      <motion.div className="backdrop" onClick={props.onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: reduce ? 0 : 0.2 }} />
      <motion.div
        ref={ref}
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        initial={reduce ? { opacity: 0 } : { x: '100%' }}
        animate={reduce ? { opacity: 1 } : { x: 0 }}
        transition={reduce ? { duration: 0.12 } : { type: 'spring', stiffness: 420, damping: 40 }}
      >
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h2 id="settings-title">Settings</h2>
          <button type="button" className="icon-btn" onClick={props.onClose} aria-label="Close settings">
            ✕
          </button>
        </div>

        <section>
          <h3>Mode</h3>
          <p>
            <span className={`badge ${live ? 'badge-accent' : 'badge-info'}`}>{live ? 'Live · Gemini (your key)' : 'Simulated (no key)'}</span>
          </p>
          <p className="muted" style={{ marginTop: 8, fontSize: 'var(--fs-sm)' }}>
            Without a key everything runs in your browser: the AI callers, the bot, the rule checks and a rough rule-based quality grader.
            Nothing is sent anywhere. With a key, quality grades and policy drafts come from Gemini; they are still advisory, so the verdict
            stays provisional.
          </p>
        </section>

        <section>
          <h3>Your Gemini key (optional)</h3>
          {live ? (
            <div className="stack">
              <p className="tone-ok">Key in use: {maskKey(getKey())}</p>
              <button
                type="button"
                className="pill pill-sm"
                onClick={() => {
                  setKey(null)
                  setTest({ kind: 'idle' })
                }}
              >
                Remove key
              </button>
            </div>
          ) : (
            <div className="stack">
              <label htmlFor="gemini-key" className="subtle">
                Paste a key from Google AI Studio
              </label>
              <div className="row" style={{ flexWrap: 'nowrap' }}>
                <input
                  id="gemini-key"
                  ref={keyInput}
                  name="gemini-key"
                  data-lpignore="true"
                  className="input"
                  type={show ? 'text' : 'password'}
                  autoComplete="off"
                  spellCheck={false}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  aria-describedby="key-note key-status"
                />
                <button type="button" className="pill pill-sm" onClick={() => setShow(!show)} aria-pressed={show}>
                  {show ? 'Hide' : 'Show'}
                </button>
              </div>
              <button type="button" className="pill pill-sm pill-primary" disabled={!draft.trim() || test.kind === 'testing'} onClick={testAndUse}>
                {test.kind === 'testing' ? 'Checking…' : 'Test key and use it'}
              </button>
            </div>
          )}
          <p id="key-status" role={test.kind === 'fail' ? 'alert' : 'status'} style={{ marginTop: 8, fontSize: 'var(--fs-sm)' }}>
            {test.kind === 'ok' && <span className="tone-ok">Key works ✓</span>}
            {test.kind === 'fail' && <span className="tone-bad">✗ {test.message}</span>}
          </p>
          <p id="key-note" className="banner banner-info" style={{ marginTop: 8 }}>
            Your key is kept in this tab's memory only: never saved to storage, never logged. Reloading the page forgets it. It is sent only
            to Google's Gemini API, directly from your browser. We have no server. Use a key with a low spend limit.
          </p>
        </section>

        <section>
          <h3>Motion</h3>
          <label className="row" style={{ cursor: 'pointer' }}>
            <input type="checkbox" checked={props.reduceMotion} onChange={(e) => props.onReduceMotion(e.target.checked)} />
            Reduce motion
          </label>
          <p className="subtle">Your system setting is always respected too.</p>
        </section>

        <section>
          <h3>Data</h3>
          <button
            type="button"
            className="pill pill-sm"
            onClick={() => {
              setKey(null)
              props.onClearData()
            }}
          >
            Clear saved preferences and key
          </button>
          <p className="subtle" style={{ marginTop: 6 }}>
            Saved: theme, tour done, reduce motion. Runs are not saved.
          </p>
        </section>

        <section style={{ borderBottom: 0 }}>
          <p className="subtle">Version web-0.1 · Fictional data.</p>
        </section>
      </motion.div>
    </>
  )
}
