import { useEffect, useId, useRef } from 'react'
import { JUDGE_INFO, SEED_SCENARIOS } from '../../engine'
import { CHECK_LABELS } from './audit'
import { maskDigits } from './parser'
import { toolErrorText, toolLabel, toolSrText } from '../../ui/toolStatus'
import type { CallAudit, MonitorCall } from './types'

/** Turn label shown to people: 1-based, same as Test Studio ("T1" is the first turn). */
export const turnLabel = (idx: number) => `T${idx + 1}`

export function CallDetail({ call, audit, onClose }: { call: MonitorCall; audit: CallAudit; onClose: () => void }) {
  const id = useId()
  const headRef = useRef<HTMLHeadingElement>(null)
  const boxRef = useRef<HTMLElement>(null)
  useEffect(() => {
    headRef.current?.focus()
  }, [audit.callId])
  // Esc closes the drill-down (the opener gets focus back; see Monitor).
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Ignore when a dialog handled it, or when this page is hidden (pages stay mounted across routes).
      if (e.key !== 'Escape' || e.defaultPrevented || !boxRef.current || boxRef.current.offsetParent === null) return
      if (document.querySelector('[role="dialog"][aria-modal="true"]')) return
      closeRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const flagsByTurn = new Map<number, string[]>()
  for (const c of audit.checks) {
    if (c.passed || c.failingTurn === null) continue
    const xs = flagsByTurn.get(c.failingTurn) ?? []
    xs.push(`${CHECK_LABELS[c.check]}: ${c.detail}`)
    flagsByTurn.set(c.failingTurn, xs)
  }
  const scenario = call.scenarioId ? SEED_SCENARIOS.find((s) => s.id === call.scenarioId) : null
  return (
    <section ref={boxRef} className="card mon-detail" aria-labelledby={`${id}-h`}>
      <div className="mon-detail-head">
        <h3 id={`${id}-h`} ref={headRef} tabIndex={-1}>
          Call {maskDigits(call.id)}
        </h3>
        <button type="button" className="pill pill-sm pill-ghost" onClick={onClose}>
          Close call <span className="subtle">(Esc)</span>
        </button>
      </div>
      <p className="subtle">
        {call.startedAt ?? 'No date'} · {scenario ? scenario.title : 'No known scenario'} · {call.transcript.turns.length} turns ·{' '}
        {call.source === 'sample' ? 'sample data (fictional)' : 'imported'}
      </p>
      <div className="mon-detail-grid">
        <ol className="mon-transcript" aria-label="Transcript">
          {call.transcript.turns.map((t) => {
            const flags = flagsByTurn.get(t.idx)
            return (
              <li key={t.idx} className={`turn ${t.speaker}${flags ? ' flagged' : ''}`}>
                <span className="turn-idx" aria-hidden="true">
                  {turnLabel(t.idx)}
                </span>
                <div className="bubble-wrap">
                  <span className="who">
                    {t.speaker === 'bot' ? 'Bot' : 'Caller'} · {turnLabel(t.idx)}
                    {t.latencyMs && call.hasLatency ? ` · ${t.latencyMs} ms` : ''}
                  </span>
                  <div className="bubble">{t.text}</div>
                  {t.toolCalls.length > 0 && (
                    <span className="mon-tools mono">
                      {t.toolCalls.map((c, i) => (
                        <span key={i} className={toolErrorText(c) ? 'tool-error' : undefined}>
                          {i > 0 ? ', ' : ''}
                          <span aria-hidden="true">{toolLabel(c)}</span>
                          <span className="sr-only">{toolSrText(c)}</span>
                        </span>
                      ))}
                    </span>
                  )}
                  {flags?.map((f, i) => (
                    <span key={i} className="flag">
                      <span aria-hidden="true">⚑</span> {f}
                    </span>
                  ))}
                </div>
              </li>
            )
          })}
        </ol>
        <div className="stack">
          <h4 className="mon-subhead">Checks</h4>
          <ul className="mon-checklist">
            {audit.checks.map((c) => (
              <li key={c.check} className={c.applicable === false ? 'skipped' : c.passed ? 'pass' : 'fail'}>
                <span className={c.applicable === false ? 'tone-muted' : c.passed ? 'tone-ok' : 'tone-bad'} aria-hidden="true">
                  {c.applicable === false ? '–' : c.passed ? '✓' : '✗'}
                </span>{' '}
                <b>{CHECK_LABELS[c.check]}</b>{' '}
                {c.applicable === false ? (
                  <span className="subtle">n/a: nothing to test on this call</span>
                ) : (
                  <span className="sr-only">{c.passed ? 'passed' : 'failed'}</span>
                )}
                {!c.passed && (
                  <span className="subtle">
                    {' '}
                    — {c.detail}
                    {c.failingTurn !== null ? ` (${turnLabel(c.failingTurn)})` : ''}
                  </span>
                )}
              </li>
            ))}
            {audit.skipped.map((s) => (
              <li key={s.check} className="skipped">
                <span className="tone-muted" aria-hidden="true">
                  –
                </span>{' '}
                <b>{CHECK_LABELS[s.check]}</b> <span className="subtle">not checked: {s.reason}</span>
              </li>
            ))}
          </ul>
          <h4 className="mon-subhead">
            Judges <span className="badge badge-info">advisory</span>
          </h4>
          <ul className="mon-checklist">
            {audit.judges.map((j) => (
              <li key={j.judge}>
                <b title={JUDGE_INFO[j.judge]}>{j.judge}</b> <span className="tabular">{j.score}</span>{' '}
                <span className="subtle">
                  ({j.source}) {j.rationale}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
