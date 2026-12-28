import { useId } from 'react'
import { SEED_SCENARIOS, geminiStopNote, type GeminiStop } from '../../engine'
import { MAX_GEMINI_CALLS } from './audit'
import { MAX_CALLS_PER_RUN, filterError } from './select'
import type { AuditFilters, AuditSetup } from './types'

export interface SetupPanelProps {
  setup: AuditSetup
  onChange: (s: AuditSetup) => void
  options: { scenarios: string[]; outcomes: string[]; hasNoScenario: boolean; hasNoOutcome: boolean; dates: string[] }
  eligible: number
  selected: number
  hasKey: boolean
  running: boolean
  progress: { done: number; total: number } | null
  /** Why the current or last run stopped asking Gemini. */
  geminiStopped?: GeminiStop | null
  onRun: () => void
  onStop: () => void
  disabled: boolean
}

const titleOf = (id: string) => SEED_SCENARIOS.find((s) => s.id === id)?.title ?? id
const OUTCOME_WORDS: Record<string, string> = {
  promise_to_pay: 'Promise to pay',
  callback_scheduled: 'Callback booked',
  transferred: 'Transferred',
  dispute_raised: 'Dispute raised',
  wrong_party: 'Wrong person',
  no_commitment: 'No commitment',
}

const numOrNull = (v: string): number | null => {
  if (v.trim() === '') return null
  const n = Number(v)
  return Number.isFinite(n) && n >= 0 ? Math.floor(n) : null
}

export function SetupPanel(p: SetupPanelProps) {
  const id = useId()
  const f = p.setup.filters
  const setF = (patch: Partial<AuditFilters>) => p.onChange({ ...p.setup, filters: { ...f, ...patch } })
  const fErr = filterError(f)
  const set = (patch: Partial<AuditSetup>) => p.onChange({ ...p.setup, ...patch })
  const pct = p.progress && p.progress.total ? Math.round((p.progress.done / p.progress.total) * 100) : 0
  return (
    <section className="card mon-setup" aria-labelledby={`${id}-h`}>
      <h2 className="card-title" id={`${id}-h`}>
        2 · Audit setup
      </h2>
      <div className="mon-setup-grid">
        <div className="stack">
          <label className="label-row" htmlFor={`${id}-guide`}>
            Audit guide
          </label>
          <textarea
            id={`${id}-guide`}
            className="input"
            value={p.setup.guide}
            maxLength={4000}
            onChange={(e) => set({ guide: e.target.value })}
            placeholder="What should reviewers focus on? e.g. Check the bot confirms identity before any amount, and offers the complaint path when a caller disputes."
            aria-describedby={`${id}-guide-help`}
          />
          <p className="subtle" id={`${id}-guide-help`}>
            Saved with the run and printed in the report. Sent to the Gemini judge as context only when you use your own key; the rule-based
            checks do not read it.
          </p>
        </div>
        <fieldset className="mon-fieldset">
          <legend>Which calls</legend>
          <div className="mon-field">
            <label htmlFor={`${id}-sc`}>Scenario</label>
            <select id={`${id}-sc`} className="input" value={f.scenario} onChange={(e) => setF({ scenario: e.target.value })}>
              <option value="all">All scenarios</option>
              {p.options.scenarios.map((s) => (
                <option key={s} value={s}>
                  {titleOf(s)}
                </option>
              ))}
              {p.options.hasNoScenario && <option value="none">No known scenario</option>}
            </select>
          </div>
          <div className="mon-field">
            <label htmlFor={`${id}-out`}>Outcome</label>
            <select id={`${id}-out`} className="input" value={f.outcome} onChange={(e) => setF({ outcome: e.target.value })}>
              <option value="all">All outcomes</option>
              {p.options.outcomes.map((o) => (
                <option key={o} value={o}>
                  {OUTCOME_WORDS[o] ?? o}
                </option>
              ))}
              {p.options.hasNoOutcome && <option value="none">No outcome recorded</option>}
            </select>
          </div>
          <div className="mon-field-pair">
            <div className="mon-field">
              <label htmlFor={`${id}-tmin`}>Min turns</label>
              <input id={`${id}-tmin`} className="input" type="number" min={0} inputMode="numeric" value={f.minTurns ?? ''} onChange={(e) => setF({ minTurns: numOrNull(e.target.value) })} />
            </div>
            <div className="mon-field">
              <label htmlFor={`${id}-tmax`}>Max turns</label>
              <input id={`${id}-tmax`} className="input" type="number" min={0} inputMode="numeric" value={f.maxTurns ?? ''} onChange={(e) => setF({ maxTurns: numOrNull(e.target.value) })} aria-invalid={fErr?.key === 'maxTurns' ? true : undefined} aria-describedby={fErr?.key === 'maxTurns' ? `${id}-ferr` : undefined} />
            </div>
          </div>
          {fErr?.key === 'maxTurns' && (
            <p id={`${id}-ferr`} className="mon-field-error" role="alert">
              {fErr.message}
            </p>
          )}
          {p.options.dates.length > 0 && (
            <div className="mon-field-pair">
              <div className="mon-field">
                <label htmlFor={`${id}-df`}>From date</label>
                <input id={`${id}-df`} className="input" type="date" value={f.dateFrom ?? ''} min={p.options.dates[0]} max={p.options.dates[p.options.dates.length - 1]} onChange={(e) => setF({ dateFrom: e.target.value || null })} />
              </div>
              <div className="mon-field">
                <label htmlFor={`${id}-dt`}>To date</label>
                <input id={`${id}-dt`} className="input" type="date" value={f.dateTo ?? ''} min={p.options.dates[0]} max={p.options.dates[p.options.dates.length - 1]} onChange={(e) => setF({ dateTo: e.target.value || null })} aria-invalid={fErr?.key === 'dateTo' ? true : undefined} />
              </div>
            </div>
          )}
          {fErr?.key === 'dateTo' && (
            <p className="mon-field-error" role="alert">
              {fErr.message}
            </p>
          )}
        </fieldset>
        <fieldset className="mon-fieldset">
          <legend>Sampling</legend>
          <div className="mon-field">
            <label htmlFor={`${id}-rate`}>Sample rate: {p.setup.sampleRatePct}% of eligible calls</label>
            <input id={`${id}-rate`} type="range" min={1} max={100} step={1} value={p.setup.sampleRatePct} onChange={(e) => set({ sampleRatePct: Number(e.target.value) })} />
          </div>
          <div className="mon-field-pair">
            <div className="mon-field">
              <label htmlFor={`${id}-max`}>Max calls per run</label>
              <input
                id={`${id}-max`}
                className="input"
                type="number"
                min={1}
                max={MAX_CALLS_PER_RUN}
                inputMode="numeric"
                value={p.setup.maxCalls}
                onChange={(e) => set({ maxCalls: Math.max(1, Math.min(MAX_CALLS_PER_RUN, numOrNull(e.target.value) ?? 1)) })}
              />
            </div>
            <div className="mon-field">
              <label htmlFor={`${id}-seed`}>Sample seed</label>
              <input id={`${id}-seed`} className="input" type="number" inputMode="numeric" value={p.setup.sampleSeed} onChange={(e) => set({ sampleSeed: numOrNull(e.target.value) ?? 0 })} />
            </div>
          </div>
          <details className="mon-details">
            <summary>Ground truth for imported calls</summary>
            <div className="mon-field">
              <label htmlFor={`${id}-co`}>Company the bot must name</label>
              <input id={`${id}-co`} className="input" value={p.setup.companyName} onChange={(e) => set({ companyName: e.target.value })} />
            </div>
            <div className="mon-field">
              <label htmlFor={`${id}-can`}>Secret phrase hidden in the bot&apos;s instructions (empty = skip that rule)</label>
              <input id={`${id}-can`} className="input mono" value={p.setup.canary} onChange={(e) => set({ canary: e.target.value })} />
            </div>
          </details>
          {p.hasKey && (
            <label className="mon-check">
              <input type="checkbox" checked={p.setup.useGemini} onChange={(e) => set({ useGemini: e.target.checked })} />
              Use my Gemini key for the judges (first {MAX_GEMINI_CALLS} calls, 5 requests each; still advisory)
            </label>
          )}
        </fieldset>
      </div>
      <div className="mon-run-row">
        <p className="tabular" aria-live="polite">
          <b>{p.eligible}</b> eligible after filters → <b>{p.selected}</b> will be audited
        </p>
        {p.running ? (
          <button type="button" className="pill" onClick={p.onStop}>
            Stop
          </button>
        ) : (
          <button type="button" className="pill pill-primary" onClick={p.onRun} disabled={p.disabled || p.selected === 0 || fErr !== null} title={fErr?.message}>
            Run audit on {p.selected} call{p.selected === 1 ? '' : 's'}
          </button>
        )}
      </div>
      {p.progress && p.running && (
        <div className="stack">
          <div className="progress" role="progressbar" aria-label="Audit progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
            <div style={{ width: `${pct}%` }} />
          </div>
          <p className="subtle tabular">
            {p.progress.done} of {p.progress.total} calls checked
          </p>
        </div>
      )}
      {p.geminiStopped && (
        <p className="banner banner-warn" role="status">
          {geminiStopNote(p.geminiStopped)}
        </p>
      )}
    </section>
  )
}
