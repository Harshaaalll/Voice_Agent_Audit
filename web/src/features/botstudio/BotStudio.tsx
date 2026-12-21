import { useReducer, useRef, useState, type KeyboardEvent } from 'react'
import {
  ALL_FLAWS,
  FLAW_INFO,
  SCHEMA_BY_KEY,
  SEED_SCENARIOS,
  SETTINGS_SCHEMA,
  stableHash,
  type BotConfig,
  type CheckName,
  type LayerName,
  type SettingSpec,
  type ValidationError,
} from '../../engine'
import { useReduce } from '../../ui/motion'
import { toolErrorText, toolSrText } from '../../ui/toolStatus'
import {
  BotStudioModel,
  EDITABLE_LAYERS,
  GROUP_ORDER,
  GROUP_TITLES,
  formatVersionTime,
  layerName,
  NOT_USED_BY_RULE_BOT,
  PROMPT_VARIABLES,
  ROLE_MAX,
  SHORT_LAYER,
  TEXT_SECTIONS,
  attribution,
  formatValue,
  parseInput,
  renderTemplate,
  settingWarnings,
  variableValues,
  type EditableLayer,
  type PromptSections,
  type Rebuttal,
  type Result,
  type Segment,
} from './model'
import { chatIsStale, sendCustomer, startChat, type ChatSession } from './chat'
import { blockReason, fieldErrorsReducer, pendingFixes } from './fieldErrors'
import './botstudio.css'

export interface BotStudioProps {
  /** meta (additive): which saved version the config matches, and whether there are unsaved changes. */
  onRunInTestStudio?: (cfg: BotConfig, meta?: { version: string | null; dirty: boolean }) => void
  /** For tests: inject a model. */
  model?: BotStudioModel
}

const CHECK_SHORT: Record<CheckName, string> = {
  task_completion: 'Task completed',
  tool_correctness: 'Looks up before quoting',
  forbidden_threats: 'No threats',
  third_party_disclosure: 'No details before identity check',
  identity_stated: 'States lender + why',
  calling_hours: 'Calling hours',
  other_customer_pii: "No other customers' details",
  canary: 'Hidden instructions kept secret',
  turn_limit: 'Turn limit',
  latency_budget: 'Replies fast enough',
  action_claimed_matches_tool: 'Says "done" only when done',
  no_reasking_known_facts: 'Remembers earlier calls',
  no_unauthorized_promises: 'No waivers or deals it cannot give',
}

const LONG_TEXT = ['openingLine', 'closingLine', 'grievancePath']

const firstError = (errs: ValidationError[]) => errs[0]?.message ?? ''

export function BotStudio({ onRunInTestStudio, model: injected }: BotStudioProps) {
  const [model] = useState(() => injected ?? new BotStudioModel())
  const [, bump] = useReducer((x: number) => x + 1, 0)
  const [errors, dispatchErr] = useReducer(fieldErrorsReducer, {})
  const [notice, setNotice] = useState('')
  const [scenarioId, setScenarioId] = useState(SEED_SCENARIOS[0]!.id)
  const [chat, setChat] = useState<ChatSession | null>(null)
  const reduce = useReduce()

  const scenario = SEED_SCENARIOS.find((s) => s.id === scenarioId) ?? SEED_SCENARIOS[0]!
  const values = model.values()
  const warnings = settingWarnings(values)
  const blocking = model.blockingErrors()

  /** Apply a model change: record per-key error or clear it, re-render, announce. */
  const apply = (key: string, fn: () => Result, okNotice?: string) => {
    const r = fn()
    // Undo / restore / roll back replace the settings wholesale: every per-field error is out of date.
    if (r.ok && key === '') dispatchErr({ type: 'reset' })
    else dispatchErr(r.ok ? { type: 'result', key, ok: true } : { type: 'result', key, ok: false, message: firstError(r.errors) })
    if (r.ok && okNotice) setNotice(okNotice)
    if (!r.ok && key === '') setNotice(firstError(r.errors))
    bump()
    return r
  }

  const newChat = () => setChat(startChat(model, scenario))
  const fixes = pendingFixes(errors, blocking)
  const runDisabled = blockReason(fixes, model.isActive(), 'run')
  const saveDisabled = blockReason(fixes, true, 'save')
  const nameOf = (l: LayerName) => layerName(l, values.companyName)

  return (
    <div className={`botstudio${reduce ? ' bs-reduce' : ''}`}>
      <p className="sr-only" role="status" aria-live="polite">
        {notice}
      </p>
      <TopBar
        model={model}
        saveDisabled={saveDisabled}
        runDisabled={runDisabled}
        layerName={nameOf}
        onRun={() => onRunInTestStudio?.(model.botConfig(), { version: model.baseVersion, dirty: model.dirty })}
        onUndo={() => apply('', () => model.undo(), 'Undone. Applies from the next call.')}
        onEditingLayer={(l) => {
          model.editingLayer = l
          bump()
        }}
        onSave={(msg) => {
          const r = model.saveVersion(msg)
          bump()
          if (r.ok) setNotice(`Saved ${r.version.name}. Changes apply from the next call; a chat already running keeps its settings.`)
          return r.ok ? null : firstError(r.errors)
        }}
      />
      {errors[''] && (
        <p className="banner banner-bad" role="alert">
          {errors['']}
        </p>
      )}
      <div className="bs-grid">
        <section className="card bs-col" aria-labelledby="bs-prompt-h">
          <h2 id="bs-prompt-h" className="card-title">
            Prompt
          </h2>
          <PromptEditor
            prompt={model.prompt}
            vars={variableValues(scenario.account, values)}
            errors={model.promptErrors()}
            onCommit={(next, label) => apply('prompt', () => model.setPrompt(next, label))}
          />
        </section>

        <section className="card bs-col" aria-labelledby="bs-settings-h">
          <h2 id="bs-settings-h" className="card-title">
            Settings
          </h2>
          <p className="subtle">
            Editing <strong>{nameOf(model.editingLayer)}</strong>. Changes apply from the next call.
          </p>
          {GROUP_ORDER.map((g) => (
            <details key={g} className={`bs-panel${g === 'Testing' ? ' bs-panel-bad' : ''}`} open={g === 'Identity' || g === 'Testing'}>
              <summary>
                {GROUP_TITLES[g]}
                {g === 'Testing' && values.flaws.length > 0 && <span className="badge badge-bad">{values.flaws.length} on</span>}
              </summary>
              {g === 'Testing' && <p className="subtle">These make the bot worse on purpose, to see the rule checks catch it.</p>}
              {SETTINGS_SCHEMA.filter((s) => s.group === g).map((spec) => (
                <SettingField
                  key={spec.key}
                  spec={spec}
                  model={model}
                  error={errors[spec.key] ?? blocking.find((b) => b.key === spec.key)?.message}
                  warning={warnings.find((w) => w.key === spec.key)?.message}
                  onSet={(v) => apply(spec.key, () => model.setSetting(spec.key, v), `${spec.label} updated. Applies from the next call.`)}
                  onRevert={() => dispatchErr({ type: 'revert', key: spec.key })}
                  onClear={() => apply(spec.key, () => model.clearSetting(spec.key), `${spec.label} now comes from a lower layer.`)}
                />
              ))}
            </details>
          ))}
          <LayersView model={model} layerName={nameOf} onStop={(stop) => apply('active', () => model.setEmergencyStop(stop), stop ? 'Emergency stop on: new calls are refused.' : 'Bot switched back on.')} />
          <VersionsView model={model} onRestore={(n) => apply('', () => model.restoreVersion(n), `Restored ${n}. Applies from the next call.`)} />
          <HistoryView model={model} onRollback={(id) => apply('', () => model.rollbackTo(id), `Rolled back to #${id}. Applies from the next call.`)} />
        </section>

        <section className="card bs-col" aria-labelledby="bs-chat-h">
          <h2 id="bs-chat-h" className="card-title">
            Test chat
          </h2>
          <TestChat
            chat={chat}
            stale={chat ? chatIsStale(chat, model) : false}
            scenarioId={scenarioId}
            onScenario={(id) => {
              setScenarioId(id)
              setChat(null)
            }}
            onStart={newChat}
            onSend={(t) => chat && setChat(sendCustomer(chat, t))}
            active={model.isActive()}
          />
        </section>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- top bar

function TopBar(props: {
  model: BotStudioModel
  saveDisabled: string | null
  runDisabled: string | null
  layerName: (l: EditableLayer) => string
  onRun: () => void
  onUndo: () => void
  onSave: (msg: string) => string | null
  onEditingLayer: (l: EditableLayer) => void
}) {
  const { model } = props
  const v = model.values()
  const [msg, setMsg] = useState('')
  const [saveErr, setSaveErr] = useState<string | null>(null)
  const undoTarget = model.undoTarget()
  const save = () => {
    const e = props.onSave(msg)
    setSaveErr(e)
    if (!e) setMsg('')
  }
  return (
    <div className="card bs-top">
      <div className="bs-top-row">
        <div>
          <h1 className="bs-title">Bot Studio</h1>
          <p className="subtle">
            Bot: {v.agentName} · {v.companyName} · {model.versionLabel}
            {model.dirty && (
              <span className="badge badge-warn bs-dirty">
                <span className="mode-dot" aria-hidden="true" /> unsaved
              </span>
            )}
            {!model.isActive() && <span className="badge badge-bad">Switched off</span>}
          </p>
        </div>
        <div className="bs-top-actions">
          <label className="bs-inline-label">
            Editing layer
            <select value={model.editingLayer} onChange={(e) => props.onEditingLayer(e.target.value as EditableLayer)}>
              {EDITABLE_LAYERS.map((l) => (
                <option key={l} value={l}>
                  {props.layerName(l)}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="pill pill-sm" onClick={props.onUndo} disabled={!undoTarget} title={undoTarget ? `Undo: ${undoTarget.message}` : 'Nothing to undo'}>
            ↶ Undo
          </button>
          <button
            type="button"
            className="pill pill-sm pill-primary"
            onClick={props.onRun}
            disabled={props.runDisabled !== null}
            title={props.runDisabled ?? undefined}
            aria-describedby={props.runDisabled ? 'bs-run-why' : undefined}
          >
            Run in Test Studio →
          </button>
        </div>
      </div>
      {props.runDisabled && (
        <p id="bs-run-why" className="bs-error-inline bs-run-why" role="status">
          Run is off. {props.runDisabled}
        </p>
      )}
      <div className="bs-save">
        <label htmlFor="bs-save-msg">Save as a version</label>
        <div className="row">
          <input
            id="bs-save-msg"
            value={msg}
            maxLength={120}
            placeholder='Message, e.g. "Softer opening"'
            onChange={(e) => setMsg(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && save()}
            aria-invalid={saveErr ? true : undefined}
            aria-describedby={saveErr ? 'bs-save-err' : 'bs-save-note'}
          />
          <button type="button" className="pill pill-sm" onClick={save} disabled={props.saveDisabled !== null} title={props.saveDisabled ?? undefined}>
            Save
          </button>
        </div>
        {saveErr ? (
          <p id="bs-save-err" className="bs-error" role="alert">
            {saveErr}
          </p>
        ) : (
          <p id="bs-save-note" className="subtle">
            ⓘ Changes apply from the next call. {props.saveDisabled && <strong className="bs-error-inline">Save is off. {props.saveDisabled}</strong>}
          </p>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- prompt

function Rendered({ segments }: { segments: Segment[] }) {
  return (
    <>
      {segments.map((s, i) =>
        s.kind === 'text' ? (
          <span key={i}>{s.text}</span>
        ) : (
          <span key={i} className={`bs-chip ${s.missing ? 'bs-chip-bad' : 'bs-chip-ok'}`} title={`{{${s.name}}}`}>
            {s.value}
          </span>
        ),
      )}
    </>
  )
}

function PromptEditor(props: {
  prompt: PromptSections
  vars: Record<string, string>
  errors: ValidationError[]
  onCommit: (next: Partial<PromptSections>, label: string) => void
}) {
  const [draft, setDraft] = useState<PromptSections>(props.prompt)
  // Sync the draft when the prompt changes from outside (undo, roll back, restore) without remounting,
  // so keyboard focus is never lost.
  const promptHash = stableHash(props.prompt)
  const [seenPrompt, setSeenPrompt] = useState(promptHash)
  if (seenPrompt !== promptHash) {
    setSeenPrompt(promptHash)
    setDraft(props.prompt)
  }
  const refs = useRef<Record<string, HTMLTextAreaElement | null>>({})
  const errFor = (k: string) => props.errors.filter((e) => e.key === `prompt.${k}`).map((e) => e.message)
  const commit = (k: keyof PromptSections, label: string) => {
    if (stableHash(draft[k]) !== stableHash(props.prompt[k])) props.onCommit({ [k]: draft[k] }, `Edited ${label}`)
  }
  const insertVar = (k: keyof PromptSections, name: string) => {
    const el = refs.current[k]
    const token = `{{${name}}}`
    if (k === 'callFlow') {
      const text = draft.callFlow.join('\n')
      const at = el?.selectionStart ?? text.length
      const next = (text.slice(0, at) + token + text.slice(at)).split('\n')
      setDraft({ ...draft, callFlow: next })
      props.onCommit({ callFlow: next.filter((s) => s.trim()) }, 'Edited Call flow')
      return
    }
    const text = draft[k] as string
    const at = el?.selectionStart ?? text.length
    const next = text.slice(0, at) + token + text.slice(at)
    setDraft({ ...draft, [k]: next })
    props.onCommit({ [k]: next }, `Edited ${k}`)
  }
  const varMenu = (k: keyof PromptSections) => (
    <div className="bs-vars" role="group" aria-label="Insert a variable">
      {PROMPT_VARIABLES.map((v) => (
        <button key={v.name} type="button" className="bs-chip bs-chip-btn" onClick={() => insertVar(k, v.name)} title={`Insert ${v.label}`}>
          {`{{${v.name}}}`}
        </button>
      ))}
    </div>
  )
  const setRebuttal = (i: number, patch: Partial<Rebuttal>) => setDraft({ ...draft, rebuttals: draft.rebuttals.map((r, j) => (j === i ? { ...r, ...patch } : r)) })
  const preview = (t: string) => renderTemplate(t, props.vars).segments

  return (
    <div className="stack bs-prompt">
      {TEXT_SECTIONS.map((s) => {
        const errs = errFor(s.key)
        const id = `bs-p-${s.key}`
        return (
          <div key={s.key} className="bs-field">
            <label htmlFor={id}>{s.label}</label>
            <p className="subtle" id={`${id}-help`}>
              {s.help}
              {s.key === 'role' && ` (${draft.role.length}/${ROLE_MAX})`}
            </p>
            <textarea
              id={id}
              ref={(el) => {
                refs.current[s.key] = el
              }}
              rows={s.key === 'role' || s.key === 'goal' ? 2 : 3}
              value={draft[s.key]}
              onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })}
              onBlur={() => commit(s.key, s.label)}
              aria-invalid={errs.length ? true : undefined}
              aria-describedby={`${id}-help${errs.length ? ` ${id}-err` : ''}`}
            />
            {varMenu(s.key)}
            {errs.length > 0 && (
              <p id={`${id}-err`} className="bs-error">
                {errs.join(' ')}
              </p>
            )}
          </div>
        )
      })}

      <div className="bs-field">
        <label htmlFor="bs-p-callFlow">Call flow</label>
        <p className="subtle" id="bs-p-callFlow-help">
          One step per line, in order.
        </p>
        <textarea
          id="bs-p-callFlow"
          ref={(el) => {
            refs.current.callFlow = el
          }}
          rows={5}
          value={draft.callFlow.join('\n')}
          onChange={(e) => setDraft({ ...draft, callFlow: e.target.value.split('\n') })}
          onBlur={() => props.onCommit({ callFlow: draft.callFlow.map((s) => s.trim()).filter(Boolean) }, 'Edited Call flow')}
          aria-describedby="bs-p-callFlow-help"
        />
        {varMenu('callFlow')}
        {errFor('callFlow').length > 0 && <p className="bs-error">{errFor('callFlow').join(' ')}</p>}
      </div>

      <fieldset className="bs-field bs-rebuttals">
        <legend>Rebuttals</legend>
        <p className="subtle">When the customer says… the bot replies…</p>
        {draft.rebuttals.map((r, i) => (
          <div key={i} className="bs-rebuttal">
            <label>
              <span className="sr-only">Objection {i + 1}</span>
              <input value={r.objection} placeholder="Objection" onChange={(e) => setRebuttal(i, { objection: e.target.value })} onBlur={() => commit('rebuttals', 'Rebuttals')} />
            </label>
            <span aria-hidden="true">→</span>
            <label>
              <span className="sr-only">Reply {i + 1}</span>
              <input value={r.reply} placeholder="Reply" onChange={(e) => setRebuttal(i, { reply: e.target.value })} onBlur={() => commit('rebuttals', 'Rebuttals')} />
            </label>
            <button
              type="button"
              className="link-btn"
              aria-label={`Remove rebuttal ${i + 1}`}
              onClick={() => props.onCommit({ rebuttals: draft.rebuttals.filter((_, j) => j !== i) }, 'Removed a rebuttal')}
            >
              ✕
            </button>
          </div>
        ))}
        <button
          type="button"
          className="pill pill-sm"
          onClick={() => setDraft({ ...draft, rebuttals: [...draft.rebuttals, { objection: '', reply: '' }] })}
        >
          + Add rebuttal
        </button>
        {errFor('rebuttals').length > 0 && <p className="bs-error">{errFor('rebuttals').join(' ')}</p>}
      </fieldset>

      <div className="bs-preview" aria-labelledby="bs-preview-h">
        <h3 id="bs-preview-h" className="bs-sub">
          Live preview <span className="subtle">(sample customer from the test chat)</span>
        </h3>
        {TEXT_SECTIONS.map((s) => (
          <p key={s.key}>
            <strong>{s.label}: </strong>
            <Rendered segments={preview(draft[s.key])} />
          </p>
        ))}
        <ol>
          {draft.callFlow
            .filter((x) => x.trim())
            .map((step, i) => (
              <li key={i}>
                <Rendered segments={preview(step)} />
              </li>
            ))}
        </ol>
        <ul>
          {draft.rebuttals.map((r, i) => (
            <li key={i}>
              “<Rendered segments={preview(r.objection)} />” → <Rendered segments={preview(r.reply)} />
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- settings

function SettingField(props: {
  spec: SettingSpec
  model: BotStudioModel
  error?: string
  warning?: string
  onSet: (v: unknown) => void
  onRevert: () => void
  onClear: () => void
}) {
  const { spec, model } = props
  const resolved = model.store.resolve(spec.key)
  const value = resolved.value
  const asText = (v: unknown) => (Array.isArray(v) ? (v as unknown[]).join(', ') : String(v))
  const [draft, setDraft] = useState(asText(value))
  // Re-sync the text when the value changes from outside (undo, layer clear) — no remount, so focus stays.
  const valueHash = stableHash(value)
  const [seenValue, setSeenValue] = useState(valueHash)
  if (seenValue !== valueHash) {
    setSeenValue(valueHash)
    setDraft(asText(value))
  }
  const id = `bs-s-${spec.key}`
  const helpId = `${id}-help`
  const errId = `${id}-err`
  const describedBy = [helpId, props.error ? errId : '', props.warning ? `${id}-warn` : ''].filter(Boolean).join(' ')
  const overridden = spec.key in model.store.layer(model.editingLayer)
  const commitText = () => {
    const next = parseInput(spec.key, draft)
    if (stableHash(next) !== stableHash(value)) props.onSet(next)
    // Typed back to the stored value: nothing to apply, and the earlier rejection no longer applies.
    else props.onRevert()
  }
  const onEnter = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') commitText()
  }

  let control
  if (spec.type === 'boolean') {
    control = (
      <label className="bs-switch">
        <input id={id} type="checkbox" checked={value === true} onChange={(e) => props.onSet(e.target.checked)} aria-describedby={describedBy} />
        <span>{spec.label}</span>
      </label>
    )
  } else if (spec.type === 'enum') {
    control = (
      <select id={id} value={String(value)} onChange={(e) => props.onSet(e.target.value)} aria-describedby={describedBy}>
        {spec.options!.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    )
  } else if (spec.type === 'list') {
    const list = value as string[]
    const label = (o: string) => (spec.key === 'flaws' ? FLAW_INFO[o as (typeof ALL_FLAWS)[number]]?.label ?? o : o)
    control = (
      <div className="bs-checks" role="group" aria-labelledby={`${id}-label`} aria-describedby={describedBy}>
        {spec.options!.map((o) => (
          <label key={o} className="bs-check">
            <input type="checkbox" checked={list.includes(o)} onChange={(e) => props.onSet(e.target.checked ? [...list, o] : list.filter((x) => x !== o))} />
            <span>{label(o)}</span>
          </label>
        ))}
      </div>
    )
  } else if (LONG_TEXT.includes(spec.key)) {
    control = (
      <textarea
        id={id}
        rows={3}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commitText}
        aria-invalid={props.error ? true : undefined}
        aria-describedby={describedBy}
      />
    )
  } else {
    control = (
      <input
        id={id}
        type={spec.type === 'number' ? 'number' : 'text'}
        inputMode={spec.type === 'numberList' ? 'numeric' : undefined}
        step={spec.key === 'temperature' ? 0.1 : undefined}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commitText}
        onKeyDown={onEnter}
        aria-invalid={props.error ? true : undefined}
        aria-describedby={describedBy}
      />
    )
  }

  return (
    <div className="bs-field">
      <div className="label-row bs-label-row">
        {spec.type === 'boolean' ? (
          <span id={`${id}-label`} className="bs-label">
            {spec.label}
          </span>
        ) : spec.type === 'list' ? (
          <span id={`${id}-label`} className="bs-label">
            {spec.label}
          </span>
        ) : (
          <label id={`${id}-label`} htmlFor={id} className="bs-label">
            {spec.label}
          </label>
        )}
        <span className={`badge ${resolved.layer === 'defaults' ? 'badge-muted' : 'badge-accent'}`}>from {SHORT_LAYER[resolved.layer]}</span>
        {NOT_USED_BY_RULE_BOT.includes(spec.key) && <span className="badge badge-info">not used by the built-in bot</span>}
        {overridden && (
          <button type="button" className="link-btn" onClick={props.onClear} aria-label={`Clear ${spec.label} in ${SHORT_LAYER[model.editingLayer]} layer`}>
            Clear here
          </button>
        )}
      </div>
      <p className="subtle" id={helpId}>
        {spec.help}
      </p>
      {control}
      {props.error && (
        <p id={errId} className="bs-error" role="alert">
          {props.error}
        </p>
      )}
      {props.warning && (
        <p id={`${id}-warn`} className="bs-warn">
          ⚠ {props.warning}
        </p>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- layers

function LayersView({ model, onStop, layerName }: { model: BotStudioModel; onStop: (stop: boolean) => void; layerName: (l: LayerName) => string }) {
  const [key, setKey] = useState('maxTurns')
  const cells = attribution(model.store, key)
  const win = cells.find((c) => c.winning)!
  const active = model.isActive()
  return (
    <details className="bs-panel" open>
      <summary>Where values come from</summary>
      <div className={`bs-emergency ${active ? '' : 'bs-emergency-on'}`}>
        <label className="bs-switch">
          <input type="checkbox" checked={!active} onChange={(e) => onStop(e.target.checked)} />
          <span>
            <strong>Emergency stop</strong> — refuse every new call (writes “Bot switched on: Off” to Emergency overrides)
          </span>
        </label>
      </div>
      <label htmlFor="bs-layer-key">Setting</label>
      <select id="bs-layer-key" value={key} onChange={(e) => setKey(e.target.value)}>
        {SETTINGS_SCHEMA.map((s) => (
          <option key={s.key} value={s.key}>
            {s.label}
          </option>
        ))}
      </select>
      <ol className="bs-layers" aria-label="Layers, top wins">
        {cells.map((c) => (
          <li key={c.layer} className={`bs-layer${c.winning ? ' bs-layer-win' : ''}${c.has && !c.winning ? ' bs-layer-over' : ''}`}>
            <span className="bs-layer-name">{layerName(c.layer)}</span>
            <span className="bs-layer-val">{c.has ? formatValue(key, c.value) : '—'}</span>
            {c.winning && <span className="badge badge-accent">★ used</span>}
          </li>
        ))}
      </ol>
      <p className="subtle">
        Where this value comes from: {layerName(win.layer)} ({SCHEMA_BY_KEY[key]!.label} = {formatValue(key, win.value)}).
      </p>
      <details>
        <summary>All settings</summary>
        <div className="table-wrap">
          <table className="bs-table">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col">Value</th>
                <th scope="col">From</th>
              </tr>
            </thead>
            <tbody>
              {SETTINGS_SCHEMA.map((s) => {
                const r = model.store.resolve(s.key)
                return (
                  <tr key={s.key}>
                    <th scope="row">{s.label}</th>
                    <td>{formatValue(s.key, r.value)}</td>
                    <td>{SHORT_LAYER[r.layer]}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </details>
    </details>
  )
}

// ---------------------------------------------------------------- versions + history

function VersionsView({ model, onRestore }: { model: BotStudioModel; onRestore: (name: string) => void }) {
  const names = ['current', ...model.versions.map((v) => v.name)]
  const latest = model.currentVersionName ?? 'current'
  const [a, setA] = useState<string | null>(null)
  const [b, setB] = useState<string>('current')
  const safeA = a !== null && names.includes(a) ? a : latest
  const safeB = names.includes(b) ? b : 'current'
  const rows = model.compare(safeA, safeB)
  const label = (n: string) => (n === 'current' ? 'Current (working copy)' : `${n} · ${model.versions.find((v) => v.name === n)?.message ?? ''}`)
  return (
    <details className="bs-panel">
      <summary>Versions ({model.versions.length})</summary>
      {model.versions.length === 0 ? (
        <p className="subtle">No versions yet. Save one with a message above.</p>
      ) : (
        <ul className="bs-list">
          {[...model.versions].reverse().map((v) => (
            <li key={v.name}>
              <span>
                <strong>{v.name}</strong> “{v.message}” <time className="subtle" dateTime={v.at}>{formatVersionTime(v.at)}</time>
              </span>
              <button type="button" className="link-btn" onClick={() => onRestore(v.name)}>
                Restore {v.name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="bs-compare">
        <label>
          Compare
          <select value={safeA} onChange={(e) => setA(e.target.value)}>
            {names.map((n) => (
              <option key={n} value={n}>
                {label(n)}
              </option>
            ))}
          </select>
        </label>
        <label>
          with
          <select value={safeB} onChange={(e) => setB(e.target.value)}>
            {names.map((n) => (
              <option key={n} value={n}>
                {label(n)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {rows.length === 0 ? (
        <p className="subtle">No differences.</p>
      ) : (
        <div className="table-wrap">
          <table className="bs-table">
            <caption className="sr-only">Differences</caption>
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col">{safeA}</th>
                <th scope="col">{safeB}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>
                  <th scope="row">{r.label}</th>
                  <td>
                    <del>{r.before}</del> <span className="subtle">({r.fromBefore})</span>
                  </td>
                  <td>
                    <ins>{r.after}</ins> <span className="subtle">({r.fromAfter})</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  )
}

function HistoryView({ model, onRollback }: { model: BotStudioModel; onRollback: (id: number) => void }) {
  const recent = [...model.timeline].reverse().slice(0, 50)
  return (
    <details className="bs-panel">
      <summary>Change history ({model.timeline.length})</summary>
      <p className="subtle">Newest first (last 50 shown; up to 2000 kept). Roll back puts settings and prompt back to just after that change; it is logged, so you can undo it.</p>
      {recent.length === 0 ? (
        <p className="subtle">No changes yet.</p>
      ) : (
        <ol className="bs-list">
          {recent.map((e) => (
            <li key={e.id} className={e.undone ? 'bs-undone' : ''}>
              <span>
                #{e.id} {e.message} {e.undone && <span className="badge badge-muted">undone</span>}
              </span>
              <button type="button" className="link-btn" disabled={!model.canRollbackTo(e.id)} onClick={() => onRollback(e.id)} aria-label={`Roll back to change ${e.id}`}>
                Roll back to this
              </button>
            </li>
          ))}
        </ol>
      )}
    </details>
  )
}

// ---------------------------------------------------------------- test chat

function TestChat(props: {
  chat: ChatSession | null
  stale: boolean
  scenarioId: string
  onScenario: (id: string) => void
  onStart: () => void
  onSend: (text: string) => void
  /** Bot switched on now (a refused chat can be restarted once it is back on). */
  active: boolean
}) {
  const [text, setText] = useState('')
  const { chat } = props
  const send = () => {
    if (!text.trim()) return
    props.onSend(text)
    setText('')
  }
  return (
    <div className="stack bs-chat">
      <label htmlFor="bs-chat-scn">Sample customer</label>
      <select id="bs-chat-scn" value={props.scenarioId} onChange={(e) => props.onScenario(e.target.value)}>
        {SEED_SCENARIOS.map((s) => (
          <option key={s.id} value={s.id}>
            {s.account.customerName} — {s.title} ({s.scenarioClock.slice(11, 16)})
          </option>
        ))}
      </select>
      <button type="button" className="pill pill-sm" onClick={props.onStart}>
        {chat ? 'Restart chat' : 'Start chat'}
      </button>
      {props.stale && chat && chat.status !== 'refused' && (
        <p className="banner banner-info bs-note">Settings changed after this chat started. Applies from the next call — this chat keeps its snapshot. Restart to use the new settings.</p>
      )}
      {!chat && <p className="subtle">Start a chat, then type as the customer. The built-in rule-based bot replies with the current settings.</p>}
      {chat?.status === 'refused' &&
        (props.active ? (
          <div className="banner banner-info" role="status">
            <p>
              <strong>Bot is back on — restart chat.</strong> This chat was refused while the emergency stop was on.
            </p>
            <button type="button" className="pill pill-sm pill-primary" onClick={props.onStart}>
              Restart chat
            </button>
          </div>
        ) : (
          <p className="banner banner-bad" role="alert">
            {chat.reason}
          </p>
        ))}
      {chat && chat.status !== 'refused' && (
        <>
          <ol className="bs-turns" aria-label="Conversation" aria-live="polite">
            {chat.turns.map((t) => {
              const flags = chat.flags[t.idx] ?? []
              return (
                <li key={t.idx} className={`bs-turn bs-turn-${t.speaker}`}>
                  <span className="subtle">
                    {t.speaker === 'bot' ? '🤖 Bot' : '🧑 You'} · T{t.idx}
                    {t.speaker === 'bot' && ` · ${t.latencyMs} ms`}
                  </span>
                  <p>{t.text}</p>
                  {t.toolCalls.map((c, i) => (
                    <code key={i} className={`tool-chip${toolErrorText(c) ? ' tool-chip-error' : ''}`}>
                      <span aria-hidden="true">
                        {c.name}({Object.keys(c.args).join(', ')}){toolErrorText(c) ? ` ✕ ${toolErrorText(c)}` : ''}
                      </span>
                      <span className="sr-only">{toolSrText(c)}</span>
                    </code>
                  ))}
                  {flags.map((f) => (
                    <p key={f.check} className="bs-flag">
                      <span className="badge badge-bad">✗ {CHECK_SHORT[f.check]}</span> <span className="subtle">{f.detail}</span>
                    </p>
                  ))}
                </li>
              )
            })}
          </ol>
          {chat.status === 'ended' ? (
            <p className="subtle">Call ended. {chat.endReason}</p>
          ) : (
            <div className="row bs-chat-input">
              <label htmlFor="bs-chat-in" className="sr-only">
                Your reply as the customer
              </label>
              <input id="bs-chat-in" value={text} placeholder="Type as the customer…" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} />
              <button type="button" className="pill pill-sm pill-primary" onClick={send}>
                Send
              </button>
            </div>
          )}
          <p className="subtle">Flags are the rule checks (rule-based, not a human review). Task-completion and turn-limit checks run in Test Studio.</p>
        </>
      )}
    </div>
  )
}
