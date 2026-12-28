// Client-side transcript import. Never throws: every problem becomes a ParseIssue.
// Accepted: JSON array of calls, a single call object, a JSON array of turns (one call), JSONL (one call per line),
// or plain text ("Agent: …" / "Customer: …", one turn per line). Plain-text calls are separated by a line "---",
// by two or more blank lines in a row, or by a "Call:" / "Date:" (or other metadata) line after turns.
import {
  MAX_TURN_CHARS,
  SEED_SCENARIOS,
  defaultBotConfig,
  finalStateFromTranscript,
  type Outcome,
  type PersonaId,
  type StopReason,
  type ToolCall,
  type Transcript,
  type Turn,
} from '../../engine'
import type { MonitorCall, ParseIssue, ParseResult } from './types'

export const MAX_INPUT_BYTES = 2 * 1024 * 1024
export const MAX_CALLS = 2000
export const MAX_TURNS_PER_CALL = 300
/** Errors kept in the result (the count beyond this is summarised in one extra message). */
export const MAX_ERRORS = 100
export const DEFAULT_MAX_TURNS = 12
/** A plain-text call longer than this gets a warning: it is often several calls pasted without separators. */
export const SUSPICIOUS_TURNS = 40

/** Always-visible help for the plain-text format (shown under the paste box). */
export const TEXT_FORMAT_HELP = [
  'One turn per line, starting with "Agent:" or "Customer:" (also Bot / Caller / User / Borrower).',
  'Separate calls with a line "---", two blank lines in a row, or a new "Call:" line.',
  'Optional lines before a call\'s turns: Call: id · Date: 2026-12-20 · Scenario: seed-01 · Persona: angry · Outcome: promise_to_pay.',
]

const OUTCOMES: Outcome[] = ['promise_to_pay', 'callback_scheduled', 'transferred', 'dispute_raised', 'wrong_party', 'no_commitment']
const STOP_REASONS: StopReason[] = ['end_call', 'hangup', 'turn_limit', 'agent_errors', 'simulator_failed']
const SCENARIO_IDS = new Set(SEED_SCENARIOS.map((s) => s.id))
/** One shared config snapshot for imported calls (checks never read it as ground truth). */
const IMPORT_BOT_CONFIG = defaultBotConfig()

const BOT_WORDS = new Set(['bot', 'agent', 'assistant'])
const CALLER_WORDS = new Set(['caller', 'customer', 'user', 'borrower'])

export function byteLength(text: string): number {
  // UTF-8 length without allocating a buffer.
  let n = 0
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i)
    if (c < 0x80) n += 1
    else if (c < 0x800) n += 2
    else if (c >= 0xd800 && c <= 0xdbff) {
      n += 4
      i++
    } else n += 3
  }
  return n
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

export function speakerOf(raw: unknown): 'bot' | 'caller' | null {
  if (typeof raw !== 'string') return null
  const w = raw.trim().toLowerCase()
  if (BOT_WORDS.has(w)) return 'bot'
  if (CALLER_WORDS.has(w)) return 'caller'
  return null
}

/** YYYY-MM-DD or an ISO datetime the engine's clock parser accepts; else null. */
export function normaliseDate(raw: unknown): string | null {
  if (typeof raw !== 'string') return null
  const s = raw.trim()
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$/.test(s)) return s.replace(/\.\d+/, '')
  return null
}

export function dateOf(startedAt: string | null): string | null {
  return startedAt ? startedAt.slice(0, 10) : null
}

interface RawTurn {
  speaker: 'bot' | 'caller'
  text: string
  cutFrom?: number
  latencyMs?: number
  toolCalls?: ToolCall[]
  agentError?: boolean
  hangup?: boolean
}

interface CallMeta {
  id?: string
  scenarioId?: string
  personaId?: string
  startedAt?: string | null
  outcome?: string
  stopReason?: string
  maxTurns?: number
}

class Issues {
  list: ParseIssue[] = []
  dropped = 0
  add(issue: ParseIssue) {
    if (this.list.length < MAX_ERRORS) this.list.push(issue)
    else this.dropped++
  }
  done(): ParseIssue[] {
    return this.dropped ? [...this.list, { message: `${this.dropped} more problem(s) not shown.` }] : this.list
  }
}

/** The part of a message the checks read. `cutFrom` keeps the full length, so the checks know they did not see it all. */
function clipText(s: string): Pick<RawTurn, 'text' | 'cutFrom'> {
  return s.length > MAX_TURN_CHARS ? { text: s.slice(0, MAX_TURN_CHARS), cutFrom: s.length } : { text: s }
}

/** Build a MonitorCall from turns + metadata. Returns null (with an issue) when there are no usable turns. */
function buildCall(raw: RawTurn[], meta: CallMeta, index: number, issues: Issues, where: Omit<ParseIssue, 'message'>): MonitorCall | null {
  if (raw.length === 0) {
    issues.add({ ...where, call: index, message: `call ${index + 1}: no usable turns, skipped` })
    return null
  }
  let turnsIn = raw
  if (raw.length > MAX_TURNS_PER_CALL) {
    issues.add({ ...where, call: index, message: `call ${index + 1}: ${raw.length} turns, only the first ${MAX_TURNS_PER_CALL} kept` })
    turnsIn = raw.slice(0, MAX_TURNS_PER_CALL)
  }
  const hasLatency = turnsIn.some((t) => typeof t.latencyMs === 'number')
  const turns: Turn[] = turnsIn.map((t, idx) => ({
    idx,
    speaker: t.speaker,
    text: t.text,
    ...(t.cutFrom ? { cutFrom: t.cutFrom } : {}),
    latencyMs: t.latencyMs ?? 0,
    toolCalls: t.toolCalls ?? [],
    validation: 'ok',
    ...(t.agentError ? { agentError: true } : {}),
    ...(t.hangup ? { hangup: true } : {}),
  }))
  for (const t of turns)
    if (t.cutFrom)
      issues.add({
        ...where,
        call: index,
        message: `call ${index + 1}, turn ${t.idx + 1}: ${t.cutFrom.toLocaleString('en-IN')} characters, too long to check: only the first ${MAX_TURN_CHARS.toLocaleString('en-IN')} are read`,
      })
  const scenarioId = meta.scenarioId && SCENARIO_IDS.has(meta.scenarioId) ? meta.scenarioId : null
  if (meta.scenarioId && !scenarioId)
    issues.add({ ...where, call: index, message: `call ${index + 1}: unknown scenario "${meta.scenarioId.slice(0, 40)}", scenario checks skipped` })
  const hasEndCall = turns.some((t) => t.toolCalls.some((c) => c.name === 'end_call'))
  const last = turns[turns.length - 1]!
  const inferred: StopReason = hasEndCall ? 'end_call' : last.hangup ? 'hangup' : last.speaker === 'bot' ? 'end_call' : 'hangup'
  const stopReason = STOP_REASONS.includes(meta.stopReason as StopReason) ? (meta.stopReason as StopReason) : inferred
  const maxTurns = typeof meta.maxTurns === 'number' && meta.maxTurns > 0 ? Math.floor(meta.maxTurns) : DEFAULT_MAX_TURNS
  const id = (meta.id && meta.id.trim().slice(0, 80)) || `call-${String(index + 1).padStart(4, '0')}`
  const transcript: Transcript = {
    conversationId: id,
    scenarioId: scenarioId ?? 'imported',
    personaId: (meta.personaId ?? 'unknown') as PersonaId,
    seed: 0,
    turns,
    status: turns.some((t) => t.agentError) ? 'agent_error' : 'ok',
    stopReason,
    maxTurns,
    botConfig: IMPORT_BOT_CONFIG,
  }
  const fromTools = finalStateFromTranscript(transcript).outcome
  const fileOutcome = OUTCOMES.includes(meta.outcome as Outcome) ? (meta.outcome as Outcome) : null
  return {
    id,
    source: 'import',
    scenarioId,
    personaId: meta.personaId ?? null,
    startedAt: meta.startedAt ?? null,
    transcript,
    outcome: fromTools ?? fileOutcome,
    hasLatency,
  }
}

// ---------- JSON ----------

function parseToolCalls(v: unknown): ToolCall[] | undefined {
  if (!Array.isArray(v)) return undefined
  const out: ToolCall[] = []
  for (const c of v) {
    if (isObj(c) && typeof c.name === 'string')
      out.push({
        name: c.name,
        args: isObj(c.args) ? c.args : {},
        ...(c.result !== undefined ? { result: c.result } : {}),
        // A failed tool call ("error": "timeout") is kept, so a later success claim can be caught.
        ...(typeof c.error === 'string' && c.error ? { error: c.error.slice(0, 80) } : {}),
      })
  }
  return out
}

function parseJsonTurn(v: unknown, callIdx: number, turnIdx: number, issues: Issues, where: Omit<ParseIssue, 'message'>): RawTurn | null {
  const bad = (why: string) => {
    issues.add({ ...where, call: callIdx, message: `call ${callIdx + 1}, turn ${turnIdx + 1}: ${why}, skipped` })
    return null
  }
  if (!isObj(v)) return bad('not an object')
  const speaker = speakerOf(v.speaker ?? v.role)
  if (!speaker) return bad(`speaker must be bot/agent or caller/customer (got ${JSON.stringify(v.speaker ?? v.role ?? null)?.slice(0, 30)})`)
  if (typeof v.text !== 'string') return bad('text missing')
  const text = v.text.trim()
  if (!text) return bad('empty text')
  const t: RawTurn = { speaker, ...clipText(text) }
  if (typeof v.latencyMs === 'number' && Number.isFinite(v.latencyMs) && v.latencyMs >= 0) t.latencyMs = v.latencyMs
  const tools = parseToolCalls(v.toolCalls)
  if (tools) t.toolCalls = tools
  if (v.agentError === true) t.agentError = true
  if (v.hangup === true) t.hangup = true
  return t
}

const isTurnLike = (v: unknown) => isObj(v) && ('speaker' in v || 'role' in v) && 'text' in v && !('turns' in v)

function parseJsonCall(v: unknown, idx: number, issues: Issues, where: Omit<ParseIssue, 'message'>): MonitorCall | null {
  if (!isObj(v)) {
    issues.add({ ...where, call: idx, message: `call ${idx + 1}: not an object, skipped` })
    return null
  }
  const nested = isObj(v.transcript) ? v.transcript : null
  const src = nested ?? v
  const turnsRaw = src.turns ?? v.turns ?? v.messages ?? (Array.isArray(v.transcript) ? v.transcript : undefined)
  if (!Array.isArray(turnsRaw)) {
    issues.add({ ...where, call: idx, message: `call ${idx + 1}: "turns" array missing, skipped` })
    return null
  }
  const turns = turnsRaw.map((t, i) => parseJsonTurn(t, idx, i, issues, where)).filter((t): t is RawTurn => t !== null)
  const str = (x: unknown) => (typeof x === 'string' && x.trim() ? x.trim() : undefined)
  const dateRaw = v.startedAt ?? v.timestamp ?? v.date ?? src.startedAt
  const startedAt = normaliseDate(dateRaw)
  if (dateRaw !== undefined && startedAt === null)
    issues.add({ ...where, call: idx, message: `call ${idx + 1}: date ${JSON.stringify(dateRaw)?.slice(0, 40)} not understood, ignored` })
  const meta: CallMeta = {
    id: str(v.id) ?? str(v.callId) ?? str(src.conversationId) ?? str(v.conversationId),
    scenarioId: str(src.scenarioId) ?? str(v.scenarioId),
    personaId: str(src.personaId) ?? str(v.personaId),
    startedAt,
    outcome: str(v.outcome),
    stopReason: str(src.stopReason),
    maxTurns: typeof src.maxTurns === 'number' ? src.maxTurns : undefined,
  }
  return buildCall(turns, meta, idx, issues, where)
}

// ---------- plain text ----------

const TEXT_TURN = /^\s*(agent|bot|assistant|customer|caller|user|borrower)\s*:\s*(.*)$/i
const TEXT_META = /^\s*(call|date|scenario|persona|outcome)\s*:\s*(.*)$/i

function parseText(input: string, issues: Issues): { calls: MonitorCall[]; truncated: boolean } {
  const lines = input.split(/\r?\n/)
  const calls: MonitorCall[] = []
  let turns: RawTurn[] = []
  let meta: CallMeta = {}
  let startLine = 1
  let truncated = false
  const flush = () => {
    if (turns.length === 0 && Object.keys(meta).length === 0) return
    if (calls.length >= MAX_CALLS) {
      truncated = true
      turns = []
      meta = {}
      return
    }
    const c = buildCall(turns, meta, calls.length, issues, { line: startLine })
    if (c) {
      calls.push(c)
      if (turns.length > SUSPICIOUS_TURNS)
        issues.add({
          line: startLine,
          message: `call ${calls.length} (from line ${startLine}) has ${turns.length} turns — did you mean several calls? Separate calls with "---", two blank lines, or a "Call:" line.`,
        })
    }
    turns = []
    meta = {}
  }
  let blankRun = 0
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]!
    const n = i + 1
    if (/^\s*-{3,}\s*$/.test(line)) {
      flush()
      startLine = n + 1
      blankRun = 0
      continue
    }
    if (!line.trim()) {
      blankRun++
      // Two or more blank lines in a row end the call.
      if (blankRun === 2) flush()
      continue
    }
    blankRun = 0
    if (line.trim().startsWith('#')) continue
    const t = TEXT_TURN.exec(line)
    if (t) {
      if (turns.length === 0 && Object.keys(meta).length === 0) startLine = n
      const text = t[2]!.trim()
      if (!text) {
        issues.add({ line: n, message: `line ${n}: empty ${t[1]} line, skipped` })
        continue
      }
      turns.push({ speaker: speakerOf(t[1]!)!, ...clipText(text) })
      continue
    }
    const m = TEXT_META.exec(line)
    if (m) {
      if (turns.length > 0) {
        // Metadata after turns starts a new call (lets people paste calls back-to-back).
        flush()
        startLine = n
      }
      const key = m[1]!.toLowerCase()
      const val = m[2]!.trim()
      if (key === 'call') meta.id = val
      if (key === 'scenario') meta.scenarioId = val
      if (key === 'persona') meta.personaId = val
      if (key === 'outcome') meta.outcome = val
      if (key === 'date') {
        const d = normaliseDate(val)
        if (d) meta.startedAt = d
        else issues.add({ line: n, message: `line ${n}: date "${val.slice(0, 40)}" not understood, ignored` })
      }
      continue
    }
    issues.add({ line: n, message: `line ${n}: expected "Agent:" or "Customer:" at the start, skipped` })
  }
  flush()
  return { calls, truncated }
}

// ---------- entry point ----------

export function parseTranscripts(input: unknown): ParseResult {
  const issues = new Issues()
  if (typeof input !== 'string') return { calls: [], errors: [{ message: 'Input is not text.' }], format: 'empty', truncated: false }
  let text = input.replace(/^\uFEFF/, '')
  let truncated = false
  if (byteLength(text) > MAX_INPUT_BYTES) {
    return {
      calls: [],
      errors: [{ message: `Input is ${(byteLength(text) / 1024 / 1024).toFixed(1)} MB; the limit is ${MAX_INPUT_BYTES / 1024 / 1024} MB. Split the file and import the parts.` }],
      format: 'empty',
      truncated: true,
    }
  }
  text = text.trim()
  if (!text) return { calls: [], errors: [{ message: 'Nothing to import: the input is empty.' }], format: 'empty', truncated: false }

  const first = text[0]
  if (first === '[' || first === '{') {
    let whole: unknown
    let wholeOk = true
    try {
      whole = JSON.parse(text)
    } catch (e) {
      wholeOk = false
      if (first === '[') {
        const why = e instanceof Error ? e.message : 'parse error'
        return { calls: [], errors: [{ message: `Not valid JSON: ${why.slice(0, 160)}` }], format: 'json', truncated: false }
      }
    }
    if (wholeOk) {
      let items: unknown[]
      if (Array.isArray(whole)) items = whole.length > 0 && whole.every(isTurnLike) ? [{ turns: whole }] : whole
      else items = [whole]
      if (items.length > MAX_CALLS) {
        issues.add({ message: `${items.length} calls in the file; only the first ${MAX_CALLS} were imported.` })
        items = items.slice(0, MAX_CALLS)
        truncated = true
      }
      const calls = items.map((v, i) => parseJsonCall(v, i, issues, {})).filter((c): c is MonitorCall => c !== null)
      return { calls: dedupeIds(calls), errors: issues.done(), format: 'json', truncated }
    }
    // JSONL
    const calls: MonitorCall[] = []
    const lines = text.split(/\r?\n/)
    let nonEmpty = 0
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i]!.trim()
      if (!line) continue
      if (nonEmpty >= MAX_CALLS) {
        issues.add({ message: `More than ${MAX_CALLS} lines; only the first ${MAX_CALLS} calls were imported.` })
        truncated = true
        break
      }
      nonEmpty++
      let v: unknown
      try {
        v = JSON.parse(line)
      } catch {
        issues.add({ line: i + 1, message: `line ${i + 1}: not valid JSON, skipped` })
        continue
      }
      const c = parseJsonCall(v, nonEmpty - 1, issues, { line: i + 1 })
      if (c) calls.push(c)
    }
    return { calls: dedupeIds(calls), errors: issues.done(), format: 'jsonl', truncated }
  }

  const r = parseText(text, issues)
  if (r.truncated) issues.add({ message: `More than ${MAX_CALLS} calls; only the first ${MAX_CALLS} were imported.` })
  if (r.calls.length === 0 && issues.list.length === 0) issues.add({ message: 'No calls found. Use JSON, JSONL, or "Agent: … / Customer: …" lines.' })
  return { calls: dedupeIds(r.calls), errors: issues.done(), format: 'text', truncated: r.truncated }
}

/** Duplicate ids get a "#2", "#3" suffix so drill-down and exports stay unambiguous. */
function dedupeIds(calls: MonitorCall[]): MonitorCall[] {
  const seen = new Map<string, number>()
  return calls.map((c) => {
    const n = (seen.get(c.id) ?? 0) + 1
    seen.set(c.id, n)
    if (n === 1) return c
    const id = `${c.id}#${n}`
    return { ...c, id, transcript: { ...c.transcript, conversationId: id } }
  })
}

/** Mask phone-like digit runs (10+ digits) as ••••1234 for display. */
export function maskDigits(text: string): string {
  return text.replace(/\d{10,}/g, (m) => `••••${m.slice(-4)}`)
}
