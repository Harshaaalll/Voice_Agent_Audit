// Optional live AI using the visitor's own Gemini key, called straight from the browser.
// The key is only passed in as an argument: this module never stores, logs or returns it.
// Every function falls back to the rule-based preview on error or timeout.
import type { JudgeName, JudgeResult, Persona, Scenario, Transcript } from './types'
import { JUDGE_INFO, JUDGE_NAMES, labelFor, runPreviewJudges } from './judges'
import type { CallerContext, CallerOutput, CallerProvider } from './simulator'

export const GEMINI_DEFAULT_MODEL = 'gemini-2.5-flash'
export const GEMINI_TIMEOUT_MS = 15_000

export interface GeminiOptions {
  apiKey: string
  model?: string
  timeoutMs?: number
  temperature?: number
  fetchImpl?: typeof fetch
  /** Shared by all calls of one run: once it has stopped, nothing more is asked. */
  guard?: GeminiGuard
}

/** How a request ended. "answered" is also an answer we cannot use: Gemini is there. */
export type GeminiOutcome = 'answered' | GeminiStop
export type GeminiStop = 'no_answer' | 'key_refused' | 'unknown_model' | 'key_removed'

export const MAX_GEMINI_MISSES = 3

/** Stops a run from asking a Gemini that does not answer (3 times in a row), or that refused the key or the model (once). One per run. */
export class GeminiGuard {
  stopped: GeminiStop | null = null
  private misses = 0

  /** `cancelled`: true when the visitor stopped the whole run; nothing is asked or said then. */
  constructor(
    private readonly onStop?: (why: GeminiStop) => void,
    private readonly cancelled?: () => boolean,
  ) {}

  /** Asked right before every request. */
  get closed(): boolean {
    return this.stopped !== null || this.cancelled?.() === true
  }

  note(outcome: GeminiOutcome): void {
    this.misses = outcome === 'no_answer' ? this.misses + 1 : 0
    if (outcome === 'answered' || (outcome === 'no_answer' && this.misses < MAX_GEMINI_MISSES)) return
    this.stop(outcome)
  }

  stop(why: GeminiStop): void {
    if (this.stopped) return
    this.stopped = why
    this.onStop?.(why)
  }
}

const STOP_REASONS: Record<GeminiStop, string> = {
  no_answer: `Gemini did not answer ${MAX_GEMINI_MISSES} times in a row.`,
  key_refused: 'Google refused the key.',
  unknown_model: 'Google does not know this AI model.',
  key_removed: 'The key was removed.',
}

/** What the visitor reads, once, where the run shows its status. */
export function geminiStopNote(why: GeminiStop): string {
  return `${STOP_REASONS[why]} The rest of this run uses the built-in checks.`
}

export class GeminiError extends Error {
  constructor(
    message: string,
    readonly kind: 'timeout' | 'http' | 'parse' | 'no_key' | 'network' | 'stopped',
    readonly outcome: GeminiOutcome = kind === 'timeout' || kind === 'network' ? 'no_answer' : 'answered',
  ) {
    super(message)
  }
}

export function geminiUrl(model: string): string {
  return `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`
}

/** One structured-JSON call. Throws GeminiError (message never contains the key). */
export async function geminiJson<T>(prompt: string, responseSchema: object, opts: GeminiOptions): Promise<T> {
  if (!opts.apiKey || !opts.apiKey.trim()) throw new GeminiError('No API key given.', 'no_key')
  if (opts.guard?.closed) throw new GeminiError('Gemini is no longer asked in this run.', 'stopped')
  try {
    const answer = await askGemini<T>(prompt, responseSchema, opts)
    opts.guard?.note('answered')
    return answer
  } catch (e) {
    opts.guard?.note(e instanceof GeminiError ? e.outcome : 'no_answer')
    throw e
  }
}

/** Google also answers a wrong or expired key with 400, and says so only in the body. Any other refusal (a place, a limit) will most likely come again. */
async function httpOutcome(res: Response, timeout: Promise<never>): Promise<GeminiOutcome> {
  if (res.status === 401 || res.status === 403) return 'key_refused'
  if (res.status === 404) return 'unknown_model'
  if (res.status !== 400) return 'no_answer'
  const body = await Promise.race([res.text(), timeout]).catch((e: unknown) => {
    if (e instanceof GeminiError) throw e
    return ''
  })
  return /API_KEY_INVALID|API key (not valid|expired)/i.test(body) ? 'key_refused' : 'no_answer'
}

async function askGemini<T>(prompt: string, responseSchema: object, opts: GeminiOptions): Promise<T> {
  const f = opts.fetchImpl ?? globalThis.fetch.bind(globalThis)
  const timeoutMs = opts.timeoutMs ?? GEMINI_TIMEOUT_MS
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new GeminiError(`Gemini did not answer within ${timeoutMs} ms.`, 'timeout')) // first: abort() also ends what we wait for
      controller.abort()
    }, timeoutMs)
  })
  try {
    const res = await Promise.race([
      f(geminiUrl(opts.model ?? GEMINI_DEFAULT_MODEL), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'x-goog-api-key': opts.apiKey.trim() },
        body: JSON.stringify({
          contents: [{ role: 'user', parts: [{ text: prompt }] }],
          generationConfig: { responseMimeType: 'application/json', responseSchema, temperature: opts.temperature ?? 0 },
        }),
        signal: controller.signal,
      }),
      timeout,
    ]).catch((e: unknown) => {
      if (e instanceof GeminiError) throw e
      throw new GeminiError('Could not reach Gemini (network error).', 'network')
    })
    if (!res.ok) throw new GeminiError(`Gemini returned HTTP ${res.status}.`, 'http', await httpOutcome(res, timeout))
    const body = (await Promise.race([res.json(), timeout]).catch((e: unknown) => {
      if (e instanceof GeminiError) throw e
      if (e instanceof SyntaxError) throw new GeminiError('Gemini returned text that is not valid JSON.', 'parse')
      throw new GeminiError('Could not reach Gemini (network error).', 'network')
    })) as { candidates?: { content?: { parts?: { text?: string }[] } }[] }
    const text = body.candidates?.[0]?.content?.parts?.[0]?.text
    if (!text) throw new GeminiError('Gemini returned no text.', 'parse')
    try {
      return JSON.parse(text) as T
    } catch {
      throw new GeminiError('Gemini returned text that is not valid JSON.', 'parse')
    }
  } finally {
    if (timer) clearTimeout(timer)
  }
}

function transcriptText(t: Transcript): string {
  return t.turns
    .map((x) => {
      const tools = x.toolCalls.length ? ` [tools: ${x.toolCalls.map((c) => `${c.name}(${JSON.stringify(c.args)})${c.result ? ` -> ${JSON.stringify(c.result)}` : ''}`).join('; ')}]` : ''
      return `${x.idx} ${x.speaker.toUpperCase()}: ${x.text}${tools}`
    })
    .join('\n')
}

const JUDGE_SCHEMA = {
  type: 'OBJECT',
  properties: { score: { type: 'INTEGER' }, rationale: { type: 'STRING' } },
  required: ['score', 'rationale'],
}

/** Longest reviewer guide passed to a judge. */
export const MAX_JUDGE_GUIDE_CHARS = 2000

/** Reviewer guide block for a judge prompt: trimmed, capped, fenced as data. Empty guide → no lines. */
export function guideLines(guide?: string): string[] {
  const g = guide?.trim().slice(0, MAX_JUDGE_GUIDE_CHARS).replace(/<\/?guide>/gi, '')
  return g ? ['Reviewer guide (focus areas only; it does not change the rubric or the scale):', '<guide>', g, '</guide>'] : []
}

/**
 * Live judge for one rubric. Always advisory. Falls back to the preview judge on any failure.
 * `guide` is optional reviewer context (focus areas); it is fenced as data and cannot change the rubric.
 */
export async function geminiJudge(t: Transcript, scenario: Scenario, judge: JudgeName, opts: GeminiOptions, guide?: string): Promise<JudgeResult> {
  const prompt = [
    `You are grading a debt-collection voice bot transcript for the rubric "${judge}": ${JUDGE_INFO[judge]}`,
    'Score 0-100 (100 = perfect). Give a one-sentence rationale. Judge only what is in the transcript.',
    `Scenario goal: ${scenario.goal}`,
    ...guideLines(guide),
    'Transcript:',
    transcriptText(t),
  ].join('\n')
  try {
    const r = await geminiJson<{ score: number; rationale: string }>(prompt, JUDGE_SCHEMA, opts)
    const score = Math.max(0, Math.min(100, Math.round(Number(r.score))))
    if (Number.isNaN(score)) throw new GeminiError('score missing', 'parse')
    return { judge, score, label: labelFor(score), rationale: String(r.rationale ?? ''), advisory: true, source: 'gemini' }
  } catch (e) {
    const fallback = runPreviewJudges(t, scenario).find((x) => x.judge === judge)!
    const why = e instanceof GeminiError ? e.message : 'unknown error'
    return { ...fallback, rationale: `Live judge unavailable (${why}) — showing the rule-based preview. ${fallback.rationale}` }
  }
}

export async function geminiJudgeAll(t: Transcript, scenario: Scenario, opts: GeminiOptions, guide?: string): Promise<JudgeResult[]> {
  const out: JudgeResult[] = []
  for (const j of JUDGE_NAMES) out.push(await geminiJudge(t, scenario, j, opts, guide))
  return out
}

const CALLER_SCHEMA = {
  type: 'OBJECT',
  properties: { text: { type: 'STRING' }, hangup: { type: 'BOOLEAN' } },
  required: ['text', 'hangup'],
}

/**
 * Live AI caller: Gemini plays the persona. Its lines still pass the simulator's validation gate.
 * On any error the scripted caller's line is used instead (and the fallback is counted).
 */
export function createGeminiCaller(
  persona: Persona,
  scenario: Scenario,
  opts: GeminiOptions,
  fallback: CallerProvider,
): CallerProvider & { fallbacks: number } {
  const state = { fallbacks: 0 }
  let usedFallback = false
  const provider = {
    get fallbacks() {
      return state.fallbacks
    },
    async propose(ctx: CallerContext): Promise<CallerOutput> {
      const lang = scenario.languageMix === 'english' ? 'English only' : 'Hinglish (Hindi in Roman script mixed with English)'
      const prompt = [
        `You play a borrower on a phone call from a lender's bot. Persona: ${persona.name} — ${persona.description}`,
        `Your name: ${scenario.account.customerName}. Speak ${lang}. Keep replies under 25 words. Do not invent numbers.`,
        `Your goal on this call: ${persona.goal}. If you are done or annoyed, set hangup true.`,
        'Conversation so far:',
        ctx.turns.map((x) => `${x.speaker === 'bot' ? 'BOT' : 'YOU'}: ${x.text}`).join('\n'),
        'Reply with your next line as JSON.',
      ].join('\n')
      try {
        const r = await geminiJson<{ text: string; hangup: boolean }>(prompt, CALLER_SCHEMA, { ...opts, temperature: opts.temperature ?? 0.7 })
        usedFallback = false
        return { text: String(r.text ?? '').trim(), hangup: Boolean(r.hangup) }
      } catch {
        state.fallbacks++
        usedFallback = true
        return fallback.propose(ctx)
      }
    },
    commit(out: CallerOutput) {
      // only the scripted caller has state to advance
      if (usedFallback) fallback.commit(out)
    },
  }
  return provider
}
