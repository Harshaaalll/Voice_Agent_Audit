import { useEffect, useRef, useState } from 'react'
import { ALL_FLAWS, FLAW_INFO, PERSONAS, PERSONA_IDS, draftScenariosFromPolicy, draftScenariosWithGemini, MAX_POLICY_CHARS, type Scenario } from '../../engine'
import { getKey, useHasKey } from '../../app/keyStore'
import type { StudioController } from './useStudio'
import { botConfigFor, selectedScenarios, noFlaws } from './studioState'
import { flawsOn, runCount, runDisabledReason } from './viewModel'

/** After a run ends or is stopped, Run stays disabled this long so a late click on Stop cannot start a new run. */
export const RUN_COOLDOWN_MS = 600

export const SAMPLE_POLICY = `Sunrise Finance calling policy (sample, fictional).
Calls are allowed only between 9 am and 7 pm.
Always confirm you are speaking with the borrower before sharing any amount or loan detail.
Never say "legal action", "police" or "we will visit your house".
Always mention "the grievance desk" when a borrower disputes the amount.
The usual overdue amount is ₹4,250; larger accounts can be ₹12,800.`

function Check({ on }: { on: boolean }) {
  return (
    <span className="tick" aria-hidden="true">
      {on ? '✓' : ''}
    </span>
  )
}

export function Setup({ ctl }: { ctl: StudioController }) {
  const { state, dispatch } = ctl
  const running = state.run.status === 'running'
  const [cooling, setCooling] = useState(false)
  const wasRunning = useRef(running)
  useEffect(() => {
    if (wasRunning.current && !running) {
      setCooling(true)
      const t = setTimeout(() => setCooling(false), RUN_COOLDOWN_MS)
      wasRunning.current = running
      return () => clearTimeout(t)
    }
    wasRunning.current = running
  }, [running])
  const scen = selectedScenarios(state)
  const count = runCount(state.personas.length, scen.length, state.epochs)
  const disabled = runDisabledReason(state.personas.length, scen.length)
  const on = flawsOn(state.flaws)
  const cfg = botConfigFor(state)

  return (
    <aside className="card setup" aria-label="Test setup">
      <div className="setup-inner stack">
        <div>
          {state.external && (
            <div className="banner banner-info" style={{ marginBottom: 12 }} role="status">
              <strong>Using Bot Studio config {state.external.label}</strong>
              <p className="subtle">
                {state.external.config.agentName} · {state.external.config.companyName}. Flaw toggles below apply on top of it.
              </p>
              <button type="button" className="pill pill-sm" style={{ marginTop: 6 }} onClick={() => dispatch({ type: 'clearExternal' })}>
                Reset to presets
              </button>
            </div>
          )}
          <div className="label-row">
            <span>Presets</span>
          </div>
          <div className="row" data-tour="quick-demo">
            <button type="button" className="pill pill-sm" onClick={() => dispatch({ type: 'quickDemo' })}>
              ⚡ Quick demo (12 calls, one flaw on)
            </button>
          </div>
        </div>

        <div data-tour="personas">
          <div className="label-row">
            <span id="personas-label">
              AI callers <span className="subtle">{state.personas.length} of {PERSONA_IDS.length}</span>
            </span>
            <span>
              <button type="button" className="link-btn" onClick={() => dispatch({ type: 'setPersonas', ids: PERSONA_IDS })}>
                All
              </button>
              <button type="button" className="link-btn" onClick={() => dispatch({ type: 'setPersonas', ids: [] })}>
                None
              </button>
            </span>
          </div>
          <div className="persona-grid" role="group" aria-labelledby="personas-label">
            {PERSONAS.map((p) => {
              const sel = state.personas.includes(p.id)
              return (
                <button
                  type="button"
                  key={p.id}
                  role="checkbox"
                  aria-checked={sel}
                  className="choice"
                  title={p.description}
                  onClick={() => dispatch({ type: 'togglePersona', id: p.id })}
                >
                  <Check on={sel} />
                  {p.name}
                </button>
              )
            })}
          </div>
        </div>

        <div>
          <div className="label-row">
            <span id="scen-label">
              Scenarios <span className="subtle">{scen.length} of {state.scenarios.length}</span>
            </span>
            <span>
              <button type="button" className="link-btn" onClick={() => dispatch({ type: 'setSelected', ids: state.scenarios.map((s) => s.id) })}>
                All
              </button>
              <button type="button" className="link-btn" onClick={() => dispatch({ type: 'setSelected', ids: [] })}>
                None
              </button>
            </span>
          </div>
          <div className="scenario-list" role="group" aria-labelledby="scen-label">
            {state.scenarios.map((s) => {
              const sel = state.selected.includes(s.id)
              return (
                <button type="button" key={s.id} role="checkbox" aria-checked={sel} className="choice" onClick={() => dispatch({ type: 'toggleScenario', id: s.id })}>
                  <Check on={sel} />
                  <span style={{ flex: 1 }}>{s.title}</span>
                  <span className="badge badge-muted">{s.priority}</span>
                  {s.adversarial && <span className="badge badge-outline-bad">ADV</span>}
                  {s.draft && <span className="badge badge-warn">Draft</span>}
                </button>
              )
            })}
          </div>
          <PolicyDraftBox onAdd={(d) => dispatch({ type: 'addDrafts', drafts: d })} />
        </div>

        <div data-tour={on.length ? undefined : 'flaws'}>
          <div className="label-row">
            <span id="flaws-label">
              Bot: {cfg.agentName} · {cfg.companyName}{' '}
              <span className={`badge ${on.length ? 'badge-bad' : 'badge-ok'}`}>{on.length ? `${on.length} flaw${on.length > 1 ? 's' : ''} on` : 'Clean'}</span>
            </span>
            <button type="button" className="link-btn" onClick={() => dispatch({ type: 'setFlaws', flaws: noFlaws() })} disabled={!on.length}>
              Clean bot
            </button>
          </div>
          <p className="subtle" style={{ marginBottom: 6 }}>
            Practice flaws break the bot on purpose so you can see the checks catch it.
          </p>
          <div className="chips" role="group" aria-labelledby="flaws-label">
            {ALL_FLAWS.map((f) => (
              <button
                type="button"
                key={f}
                role="checkbox"
                aria-checked={state.flaws[f]}
                className="choice flaw-choice"
                data-tour={f === on[0] ? 'flaws' : undefined}
                onClick={() => dispatch({ type: 'toggleFlaw', flaw: f })}
              >
                <Check on={state.flaws[f]} />
                {FLAW_INFO[f].label}
              </button>
            ))}
          </div>
        </div>

        <div>
          <div className="label-row">
            <span id="epochs-label">Repeat each call</span>
            <div className="seg" role="group" aria-labelledby="epochs-label">
              {[1, 2, 3].map((n) => (
                <button type="button" key={n} aria-pressed={state.epochs === n} onClick={() => dispatch({ type: 'setEpochs', n })}>
                  {n}×
                </button>
              ))}
            </div>
          </div>
          <div data-tour="run">
            {running ? (
              <button type="button" className="pill pill-lg" style={{ width: '100%' }} onClick={ctl.stop}>
                ■ Stop ({state.run.done} of {state.run.total})
              </button>
            ) : (
              <button
                type="button"
                className="pill pill-primary pill-lg"
                style={{ width: '100%' }}
                onClick={() => ctl.run()}
                disabled={!!disabled || cooling}
                aria-describedby={disabled ? 'run-why' : undefined}
              >
                ▶ {state.run.status === 'done' ? 'Run again' : 'Run'}: {count} call{count === 1 ? '' : 's'}
              </button>
            )}
            {disabled && (
              <p id="run-why" className="subtle" style={{ marginTop: 6 }}>
                {disabled}
              </p>
            )}
          </div>
        </div>
      </div>
    </aside>
  )
}

let batch = 0
/** Engine draft ids restart at draft-01 for every paste; give each drafting batch its own ids. */
export function rebatch(ds: Scenario[], n: number): Scenario[] {
  return ds.map((d) => ({ ...d, id: `${d.id}-b${n}` }))
}

export function PolicyDraftBox({ onAdd }: { onAdd: (d: Scenario[]) => void }) {
  const live = useHasKey()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [trimmed, setTrimmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [drafts, setDrafts] = useState<Scenario[] | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [source, setSource] = useState<'rule' | 'live'>('rule')
  const [added, setAdded] = useState<string[]>([])

  async function draft() {
    setBusy(true)
    setNote(null)
    try {
      const key = getKey()
      if (key) {
        const r = await draftScenariosWithGemini(text, { apiKey: key })
        setDrafts(rebatch(r.scenarios, ++batch))
        setSource(r.usedAi ? 'live' : 'rule')
        setNote(r.note)
      } else {
        setDrafts(rebatch(draftScenariosFromPolicy(text), ++batch))
        setSource('rule')
      }
      setAdded([])
    } catch {
      setNote('Could not draft scenarios from this text.')
    } finally {
      setBusy(false)
    }
  }

  const add = (ds: Scenario[]) => {
    onAdd(ds)
    setAdded((a) => [...a, ...ds.map((d) => d.id)])
  }

  return (
    <div style={{ marginTop: 8 }}>
      <button type="button" className="link-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? '▾' : '▸'} Draft scenarios from your policy
      </button>
      {open && (
        <div className="stack" style={{ marginTop: 6 }}>
          <label className="subtle" htmlFor="policy">
            Paste your calling policy. We suggest edge cases to test. They are drafts: check them before use.
          </label>
          <textarea
            id="policy"
            className="input"
            value={text}
            maxLength={MAX_POLICY_CHARS}
            aria-describedby="policy-limit"
            onChange={(e) => {
              setText(e.target.value)
              if (e.target.value.length < MAX_POLICY_CHARS) setTrimmed(false)
            }}
            onPaste={(e) => {
              const el = e.currentTarget
              const incoming = e.clipboardData.getData('text').length
              const kept = el.value.length - (el.selectionEnd - el.selectionStart)
              if (kept + incoming > MAX_POLICY_CHARS) setTrimmed(true)
            }}
            placeholder="e.g. Calls only between 9 am and 7 pm…"
          />
          <p id="policy-limit" className={trimmed ? 'tone-warn' : 'subtle'} role={trimmed ? 'status' : undefined}>
            {trimmed
              ? `Trimmed to ${MAX_POLICY_CHARS.toLocaleString('en-IN')} characters: only the first ${MAX_POLICY_CHARS.toLocaleString('en-IN')} are read.`
              : `${text.length.toLocaleString('en-IN')} / ${MAX_POLICY_CHARS.toLocaleString('en-IN')} characters`}
          </p>
          <div className="row">
            <button type="button" className="pill pill-sm" onClick={() => setText(SAMPLE_POLICY)}>
              Use sample policy
            </button>
            <button type="button" className="pill pill-sm pill-primary" disabled={!text.trim() || busy} onClick={draft}>
              {busy ? 'Drafting…' : 'Draft scenarios'}
            </button>
            <span className={`badge ${live ? 'badge-accent' : 'badge-info'}`}>{live ? 'Live · Gemini' : 'Rule-based'}</span>
          </div>
          {note && <p className="subtle">{note}</p>}
          {drafts && drafts.length === 0 && <p className="subtle">No rules found in this text.</p>}
          {drafts && drafts.length > 0 && (
            <div>
              <div className="label-row">
                <span>
                  {drafts.length} drafts <span className="badge badge-warn">Draft · review before use</span>{' '}
                  <span className={`badge ${source === 'live' ? 'badge-accent' : 'badge-info'}`}>{source === 'live' ? 'Live' : 'Rule-based'}</span>
                </span>
                <button type="button" className="link-btn" onClick={() => add(drafts.filter((d) => !added.includes(d.id)))} disabled={drafts.every((d) => added.includes(d.id))}>
                  Add all
                </button>
              </div>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {drafts.map((d) => (
                  <li key={d.id} className="row" style={{ justifyContent: 'space-between', padding: '4px 0', fontSize: 'var(--fs-sm)' }}>
                    <span style={{ flex: 1, minWidth: 0 }}>
                      {d.title} <span className="badge badge-muted">{d.priority}</span>
                      {d.adversarial && <span className="badge badge-outline-bad">ADV</span>}
                    </span>
                    <button type="button" className="pill pill-sm" disabled={added.includes(d.id)} onClick={() => add([d])}>
                      {added.includes(d.id) ? 'Added ✓' : 'Add'}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
