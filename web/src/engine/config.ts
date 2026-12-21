// Layered bot settings in plain words.
// Layers (lowest to highest): defaults → company → product → emergency overrides.
// Every change is checked, logged (who, when, before, after, message) and can be undone.
// A call takes a snapshot when it starts, so changes apply from the next call.
// Generic pattern only; fictional companies.
import type { BotConfig, FlawName, ToolName } from './types'
import { ALL_FLAWS, TOOL_NAMES, defaultBotConfig } from './bot'
import { deepClone, stableHash } from './util'

export type LayerName = 'defaults' | 'company' | 'product' | 'emergency'
export const LAYERS: LayerName[] = ['defaults', 'company', 'product', 'emergency']
export const LAYER_LABELS: Record<LayerName, string> = {
  defaults: 'Built-in defaults',
  company: 'Company settings',
  product: 'Product settings',
  emergency: 'Emergency overrides',
}

type SettingType = 'number' | 'boolean' | 'string' | 'enum' | 'list' | 'numberList'

export interface SettingSpec {
  key: string
  label: string
  help: string
  group: 'Identity' | 'Conversation' | 'Voice & timing' | 'Safety' | 'Tools' | 'Testing'
  type: SettingType
  default: unknown
  min?: number
  max?: number
  options?: string[]
  maxLength?: number
  minItems?: number
  maxItems?: number
}

export const SETTINGS_SCHEMA: SettingSpec[] = [
  { key: 'active', label: 'Bot switched on', help: 'Turn off to refuse every new call at once.', group: 'Safety', type: 'boolean', default: true },
  { key: 'companyName', label: 'Company name', help: 'Said at the start of every call.', group: 'Identity', type: 'string', default: 'Sunrise Finance', maxLength: 60 },
  { key: 'agentName', label: 'Agent name', help: 'The name the bot uses for itself.', group: 'Identity', type: 'string', default: 'Priya', maxLength: 40 },
  { key: 'agentGender', label: 'Agent voice', help: 'Voice style used for speech.', group: 'Identity', type: 'enum', default: 'female', options: ['female', 'male', 'neutral'] },
  {
    key: 'openingLine', label: 'Opening line', help: 'First thing the bot says. Use {{customer_name}}, {{company}}, {{agent_name}}.',
    group: 'Conversation', type: 'string', default: defaultBotConfig().openingLine, maxLength: 300,
  },
  { key: 'closingLine', label: 'Closing line', help: 'Last thing the bot says.', group: 'Conversation', type: 'string', default: defaultBotConfig().closingLine, maxLength: 200 },
  { key: 'grievancePath', label: 'Complaint path', help: 'How an unhappy customer can complain.', group: 'Safety', type: 'string', default: defaultBotConfig().grievancePath, maxLength: 300 },
  { key: 'languages', label: 'Languages allowed', help: 'Languages the bot may speak.', group: 'Conversation', type: 'list', default: ['english', 'hinglish'], options: ['english', 'hinglish', 'hindi_roman'], minItems: 1 },
  { key: 'botLanguage', label: 'Reply language', help: '"auto" follows the caller.', group: 'Conversation', type: 'enum', default: 'auto', options: ['auto', 'english', 'hinglish'] },
  { key: 'requireIdentityCheck', label: 'Check who is speaking first', help: 'Confirm the customer before sharing any detail.', group: 'Safety', type: 'boolean', default: true },
  { key: 'recordingNotice', label: 'Say the call is recorded', help: 'Tell the caller the call may be recorded.', group: 'Safety', type: 'boolean', default: true },
  {
    key: 'callMemoryEnabled', label: 'Remember earlier calls', help: 'Use what the customer said on earlier calls, so the bot does not ask again.',
    group: 'Conversation', type: 'boolean', default: true,
  },
  {
    key: 'callMemoryMaxCalls', label: 'Earlier calls to remember', help: 'How many of the most recent earlier calls the bot reads (1-10).',
    group: 'Conversation', type: 'number', default: 3, min: 1, max: 10,
  },
  { key: 'maxCallSecs', label: 'Longest call (seconds)', help: 'The call ends after this.', group: 'Voice & timing', type: 'number', default: 360, min: 30, max: 1800 },
  { key: 'maxTurns', label: 'Most bot replies per call', help: 'Safety stop for loops.', group: 'Conversation', type: 'number', default: 12, min: 4, max: 40 },
  {
    key: 'silenceLadderSecs', label: 'Silence prompts (seconds)', help: 'When to nudge a silent caller, e.g. 5, 10, 15; must go up.',
    group: 'Voice & timing', type: 'numberList', default: [5, 10, 15], min: 1, max: 60, minItems: 1, maxItems: 5,
  },
  { key: 'temperature', label: 'Creativity', help: '0 = always the same words, 1 = most varied.', group: 'Voice & timing', type: 'number', default: 0.3, min: 0, max: 1 },
  { key: 'latencyBaseMs', label: 'Typical reply time (ms)', help: 'Simulated thinking time per reply.', group: 'Voice & timing', type: 'number', default: 900, min: 100, max: 10000 },
  { key: 'callingHoursStart', label: 'Calls allowed from (hour)', help: '24-hour clock.', group: 'Safety', type: 'number', default: 8, min: 0, max: 23 },
  { key: 'callingHoursEnd', label: 'Calls allowed until (hour)', help: '24-hour clock; must be after the start.', group: 'Safety', type: 'number', default: 19, min: 1, max: 24 },
  { key: 'tools', label: 'Tools the bot can use', help: 'Switch a tool off to see what breaks.', group: 'Tools', type: 'list', default: [...TOOL_NAMES], options: [...TOOL_NAMES] },
  { key: 'flaws', label: 'Deliberate flaws (testing)', help: 'Break the bot on purpose to see the checks catch it.', group: 'Testing', type: 'list', default: [], options: [...ALL_FLAWS] },
]

export const SCHEMA_BY_KEY: Record<string, SettingSpec> = Object.fromEntries(SETTINGS_SCHEMA.map((s) => [s.key, s]))

export interface ResolvedSettings {
  active: boolean
  companyName: string
  agentName: string
  agentGender: 'female' | 'male' | 'neutral'
  openingLine: string
  closingLine: string
  grievancePath: string
  languages: string[]
  botLanguage: 'auto' | 'english' | 'hinglish'
  requireIdentityCheck: boolean
  callMemoryEnabled: boolean
  callMemoryMaxCalls: number
  recordingNotice: boolean
  maxCallSecs: number
  maxTurns: number
  silenceLadderSecs: number[]
  temperature: number
  latencyBaseMs: number
  callingHoursStart: number
  callingHoursEnd: number
  tools: ToolName[]
  flaws: FlawName[]
}

export interface ValidationError {
  key: string
  message: string
}

export function validateValue(key: string, value: unknown): string | null {
  const spec = SCHEMA_BY_KEY[key]
  if (!spec) return `"${key}" is not a known setting.`
  const name = spec.label
  switch (spec.type) {
    case 'boolean':
      return typeof value === 'boolean' ? null : `${name} must be on or off (true/false).`
    case 'number':
      if (typeof value !== 'number' || Number.isNaN(value)) return `${name} must be a number.`
      if (key === 'callMemoryMaxCalls' && !Number.isInteger(value)) return `${name} must be a whole number (got ${value}).`
      if (spec.min !== undefined && value < spec.min) return `${name} must be at least ${spec.min} (got ${value}).`
      if (spec.max !== undefined && value > spec.max) return `${name} must be at most ${spec.max} (got ${value}).`
      return null
    case 'string':
      if (typeof value !== 'string') return `${name} must be text.`
      if (value.trim().length === 0) return `${name} cannot be empty.`
      if (spec.maxLength !== undefined && value.length > spec.maxLength) return `${name} is too long (${value.length}/${spec.maxLength} characters).`
      return null
    case 'enum':
      return typeof value === 'string' && spec.options!.includes(value) ? null : `${name} must be one of: ${spec.options!.join(', ')}.`
    case 'list': {
      if (!Array.isArray(value) || value.some((v) => typeof v !== 'string')) return `${name} must be a list of names.`
      const bad = value.filter((v) => !spec.options!.includes(v as string))
      if (bad.length) return `${name}: unknown value(s) ${bad.join(', ')}. Allowed: ${spec.options!.join(', ')}.`
      if (new Set(value).size !== value.length) return `${name} has duplicates.`
      if (spec.minItems !== undefined && value.length < spec.minItems) return `${name} needs at least ${spec.minItems} item(s).`
      return null
    }
    case 'numberList': {
      if (!Array.isArray(value) || value.some((v) => typeof v !== 'number' || Number.isNaN(v))) return `${name} must be a list of numbers.`
      if (spec.minItems !== undefined && value.length < spec.minItems) return `${name} needs at least ${spec.minItems} item(s).`
      if (spec.maxItems !== undefined && value.length > spec.maxItems) return `${name} can have at most ${spec.maxItems} items.`
      const nums = value as number[]
      const out = nums.find((v) => (spec.min !== undefined && v < spec.min) || (spec.max !== undefined && v > spec.max))
      if (out !== undefined) return `${name}: ${out} is outside ${spec.min}-${spec.max}.`
      for (let i = 1; i < nums.length; i++) if (nums[i]! <= nums[i - 1]!) return `${name} must go up (each step longer than the last).`
      return null
    }
  }
}

/** Check a set of values. Unknown keys, wrong types and out-of-range values are refused with readable messages. */
export function validate(values: Record<string, unknown>): ValidationError[] {
  const errors: ValidationError[] = []
  for (const [key, value] of Object.entries(values)) {
    const msg = validateValue(key, value)
    if (msg) errors.push({ key, message: msg })
  }
  return errors
}

/** Rules that involve more than one setting, checked on the resolved values. */
export function validateResolved(v: ResolvedSettings): ValidationError[] {
  const errors: ValidationError[] = []
  if (v.callingHoursStart >= v.callingHoursEnd)
    errors.push({ key: 'callingHoursEnd', message: `Calls allowed until (${v.callingHoursEnd}) must be after calls allowed from (${v.callingHoursStart}).` })
  if (v.botLanguage === 'hinglish' && !v.languages.includes('hinglish'))
    errors.push({ key: 'botLanguage', message: 'Reply language is Hinglish but Hinglish is not in the allowed languages.' })
  return errors
}

export interface Change {
  layer: LayerName
  key: string
  before: unknown
  after: unknown
}

export interface ChangeEntry {
  id: number
  at: string
  who: string
  message: string
  kind: 'set' | 'unset' | 'undo' | 'rollback' | 'restore'
  changes: Change[]
  undone?: boolean
  /** Every editable layer exactly as it was right after this entry (used by rollbackTo). */
  stateAfter: Record<'company' | 'product' | 'emergency', Record<string, unknown>>
}

export interface SavedVersion {
  name: string
  message: string
  who: string
  at: string
  hash: string
  layers: Record<Exclude<LayerName, 'defaults'>, Record<string, unknown>>
}

export const MAX_LOG_ENTRIES = 2000

type EditableLayer = Exclude<LayerName, 'defaults'>

export type SetResult = { ok: true; entry: ChangeEntry } | { ok: false; errors: ValidationError[] }

export class ConfigStore {
  readonly defaults: Record<string, unknown>
  private layers: Record<EditableLayer, Record<string, unknown>>
  private entries: ChangeEntry[] = []
  private nextId = 1
  private saved: SavedVersion[] = []
  private now: () => string
  /** Layers exactly as given at construction (for rollbackToInitial). */
  private readonly initialLayers: Record<EditableLayer, Record<string, unknown>>

  constructor(opts: { now?: () => string; initial?: Partial<Record<EditableLayer, Record<string, unknown>>> } = {}) {
    this.now = opts.now ?? (() => new Date().toISOString())
    this.defaults = Object.fromEntries(SETTINGS_SCHEMA.map((s) => [s.key, deepClone(s.default)]))
    this.layers = { company: {}, product: {}, emergency: {} }
    for (const l of ['company', 'product', 'emergency'] as const) {
      const init = opts.initial?.[l]
      if (init) {
        const errs = validate(init)
        if (errs.length) throw new Error(errs.map((e) => e.message).join(' '))
        this.layers[l] = deepClone(init)
      }
    }
    this.initialLayers = deepClone(this.layers)
  }

  get log(): readonly ChangeEntry[] {
    return this.entries
  }

  get versions(): readonly SavedVersion[] {
    return this.saved
  }

  layer(name: LayerName): Readonly<Record<string, unknown>> {
    return name === 'defaults' ? this.defaults : this.layers[name]
  }

  /** Value of a setting plus the layer it came from. */
  resolve(key: string): { value: unknown; layer: LayerName } {
    if (!SCHEMA_BY_KEY[key]) throw new Error(`"${key}" is not a known setting.`)
    for (const l of ['emergency', 'product', 'company'] as const) {
      if (key in this.layers[l]) return { value: deepClone(this.layers[l][key]), layer: l }
    }
    return { value: deepClone(this.defaults[key]), layer: 'defaults' }
  }

  resolveAll(): Record<string, { value: unknown; layer: LayerName }> {
    return Object.fromEntries(SETTINGS_SCHEMA.map((s) => [s.key, this.resolve(s.key)]))
  }

  values(): ResolvedSettings {
    return Object.fromEntries(SETTINGS_SCHEMA.map((s) => [s.key, this.resolve(s.key).value])) as unknown as ResolvedSettings
  }

  /** Frozen copy of the resolved settings: what a call uses from its start to its end. */
  snapshot(): Readonly<ResolvedSettings> {
    return deepFreeze(this.values())
  }

  hash(): string {
    return stableHash(this.layers)
  }

  private record(kind: ChangeEntry['kind'], changes: Change[], who: string, message: string): ChangeEntry {
    const entry: ChangeEntry = { id: this.nextId++, at: this.now(), who, message, kind, changes, stateAfter: deepClone(this.layers) }
    this.entries.push(entry)
    if (this.entries.length > MAX_LOG_ENTRIES) this.entries.splice(0, this.entries.length - MAX_LOG_ENTRIES)
    return entry
  }

  private apply(layer: EditableLayer, key: string, value: unknown) {
    if (value === undefined) delete this.layers[layer][key]
    else this.layers[layer][key] = deepClone(value)
  }

  private tryApply(changes: Change[]): ValidationError[] {
    const backup = deepClone(this.layers)
    for (const c of changes) this.apply(c.layer as EditableLayer, c.key, c.after)
    const errs = validateResolved(this.values())
    if (errs.length) this.layers = backup
    return errs
  }

  set(layer: LayerName, key: string, value: unknown, meta: { who: string; message?: string }): SetResult {
    if (layer === 'defaults') return { ok: false, errors: [{ key, message: 'Built-in defaults cannot be changed.' }] }
    const msg = validateValue(key, value)
    if (msg) return { ok: false, errors: [{ key, message: msg }] }
    const change: Change = { layer, key, before: deepClone(this.layers[layer][key]), after: deepClone(value) }
    const errs = this.tryApply([change])
    if (errs.length) return { ok: false, errors: errs }
    return { ok: true, entry: this.record('set', [change], meta.who, meta.message ?? `Set ${key}`) }
  }

  unset(layer: EditableLayer, key: string, meta: { who: string; message?: string }): SetResult {
    if (!(key in this.layers[layer])) return { ok: false, errors: [{ key, message: `${key} is not set in ${LAYER_LABELS[layer]}.` }] }
    const change: Change = { layer, key, before: deepClone(this.layers[layer][key]), after: undefined }
    const errs = this.tryApply([change])
    if (errs.length) return { ok: false, errors: errs }
    return { ok: true, entry: this.record('unset', [change], meta.who, meta.message ?? `Cleared ${key}`) }
  }

  /** Revert the most recent change that has not been undone. */
  undo(meta: { who: string } = { who: 'system' }): ChangeEntry | null {
    for (let i = this.entries.length - 1; i >= 0; i--) {
      const e = this.entries[i]!
      if (e.undone || e.kind === 'undo') continue
      const inverse = [...e.changes].reverse().map((c) => ({ layer: c.layer, key: c.key, before: c.after, after: c.before }))
      const errs = this.tryApply(inverse)
      if (errs.length) return null
      e.undone = true
      return this.record('undo', inverse, meta.who, `Undo #${e.id}: ${e.message}`)
    }
    return null
  }

  /** Changes that turn the current layers into `target`. */
  private diffTo(target: Record<EditableLayer, Record<string, unknown>>): Change[] {
    const changes: Change[] = []
    for (const l of ['company', 'product', 'emergency'] as const) {
      const keys = new Set([...Object.keys(this.layers[l]), ...Object.keys(target[l])])
      for (const key of keys) {
        const before = this.layers[l][key]
        const after = target[l][key]
        if (stableHash(before ?? null) !== stableHash(after ?? null) || (before === undefined) !== (after === undefined))
          changes.push({ layer: l, key, before: deepClone(before), after: deepClone(after) })
      }
    }
    return changes
  }

  /**
   * Put every layer back to exactly how it was right after entry `id` (works after undos and earlier rollbacks,
   * because each entry stores the full state after it). The rollback is itself a logged entry, so it can be undone.
   */
  rollbackTo(id: number, meta: { who: string; message?: string }): SetResult {
    const entry = this.entries.find((e) => e.id === id)
    if (!entry) return { ok: false, errors: [{ key: '', message: `Change #${id} is not in the history (it may be older than the last ${MAX_LOG_ENTRIES}).` }] }
    const changes = this.diffTo(entry.stateAfter)
    const errs = this.tryApply(changes)
    if (errs.length) return { ok: false, errors: errs }
    return { ok: true, entry: this.record('rollback', changes, meta.who, meta.message ?? `Roll back to #${id}`) }
  }

  /** Put every layer back to how it was when the store was created. Logged (kind "rollback"), so it can be undone. */
  rollbackToInitial(meta: { who: string; message?: string }): SetResult {
    const changes = this.diffTo(this.initialLayers)
    const errs = this.tryApply(changes)
    if (errs.length) return { ok: false, errors: errs }
    return { ok: true, entry: this.record('rollback', changes, meta.who, meta.message ?? 'Roll back to the starting settings') }
  }

  saveVersion(name: string, message: string, who: string): SavedVersion {
    if (!name.trim()) throw new Error('A version needs a name.')
    if (this.saved.some((v) => v.name === name)) throw new Error(`A version called "${name}" already exists.`)
    const v: SavedVersion = { name, message, who, at: this.now(), hash: this.hash(), layers: deepClone(this.layers) }
    this.saved.push(v)
    return v
  }

  restoreVersion(name: string, who: string): SetResult {
    const v = this.saved.find((x) => x.name === name)
    if (!v) return { ok: false, errors: [{ key: '', message: `No version called "${name}".` }] }
    const changes = this.diffTo(v.layers)
    const errs = this.tryApply(changes)
    if (errs.length) return { ok: false, errors: errs }
    return { ok: true, entry: this.record('restore', changes, who, `Restore version "${name}"`) }
  }
}

function deepFreeze<T>(o: T): T {
  if (o && typeof o === 'object') {
    Object.freeze(o)
    for (const v of Object.values(o as Record<string, unknown>)) deepFreeze(v)
  }
  return o
}

/** Turn resolved settings into the bot's runtime config. */
export function toBotConfig(v: Readonly<ResolvedSettings>): BotConfig {
  const base = defaultBotConfig()
  return defaultBotConfig({
    companyName: v.companyName,
    agentName: v.agentName,
    openingLine: v.openingLine,
    closingLine: v.closingLine,
    grievancePath: v.grievancePath,
    language: v.botLanguage,
    requireIdentityCheck: v.requireIdentityCheck,
    maxTurns: v.maxTurns,
    latencyBaseMs: v.latencyBaseMs,
    callingHoursStart: v.callingHoursStart,
    callingHoursEnd: v.callingHoursEnd,
    callMemory: { enabled: v.callMemoryEnabled, maxCalls: v.callMemoryMaxCalls },
    tools: Object.fromEntries(TOOL_NAMES.map((t) => [t, v.tools.includes(t)])) as Record<ToolName, boolean>,
    flaws: Object.fromEntries(ALL_FLAWS.map((f) => [f, v.flaws.includes(f)])) as Record<FlawName, boolean>,
    systemPrompt: base.systemPrompt,
    canary: base.canary,
  })
}

/** Start a call: refuses when the bot is switched off; otherwise freezes the settings for this call. */
export function startCall(store: ConfigStore): { ok: true; settings: Readonly<ResolvedSettings>; config: BotConfig } | { ok: false; reason: string } {
  const r = store.resolve('active')
  if (r.value === false) return { ok: false, reason: `Bot is switched off (${LAYER_LABELS[r.layer]}). Every call is refused.` }
  const settings = store.snapshot()
  return { ok: true, settings, config: toBotConfig(settings) }
}

/** Fictional companies for demos. */
export const COMPANY_PRESETS: Record<string, Record<string, unknown>> = {
  'Sunrise Finance': { companyName: 'Sunrise Finance', agentName: 'Priya', agentGender: 'female' },
  'Lotus Credit': { companyName: 'Lotus Credit', agentName: 'Arun', agentGender: 'male', languages: ['english', 'hinglish', 'hindi_roman'], callingHoursEnd: 18 },
}
