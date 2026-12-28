// A run that stops asking a Gemini that does not answer. Synthetic patterns, made so that the number of requests is known.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defaultBotConfig } from '../bot'
import { GeminiError, GeminiGuard, createGeminiCaller, geminiJson, geminiJudge, geminiJudgeAll, geminiStopNote, type GeminiStop } from '../gemini'
import { runPreviewJudges } from '../judges'
import { getPersona } from '../personas'
import { getScenario } from '../scenarios'
import { createScriptedCaller, simulateConversation } from '../simulator'
import { createRng } from '../util'

const KEY = 'test-key-not-real'
const AWAY = ['timeout', 'stalled', 'network', 'broken_off', 'e429', 'e500', 'e503', 'e400', 'e400_place', 'e400_stalled', 'e402', 'e413', 'e422'] as const
const KEY_REFUSED = ['e400_key', 'e400_expired', 'e401', 'e403'] as const
/** Gemini did answer, only not with something we can use: it breaks a row of silences. */
const ODD = ['not_json', 'no_text'] as const
type Kind = 'ok' | 'e404' | (typeof AWAY)[number] | (typeof KEY_REFUSED)[number] | (typeof ODD)[number]

const answer = (text: string) => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text }] } }] }))
const never = () => new Promise<never>(() => {})
const googleError = (message: string, reason: string) =>
  new Response(JSON.stringify({ error: { code: 400, message, status: 'INVALID_ARGUMENT', details: [{ reason }] } }), { status: 400 })

function reply(kind: Kind): Promise<Response> | Response {
  switch (kind) {
    case 'ok':
      return answer('{"score": 91, "rationale": "fine", "text": "Yes, speaking.", "hangup": false}')
    case 'timeout':
      return never()
    case 'stalled':
      return Object.assign(answer(''), { json: never })
    case 'network':
      return Promise.reject(new TypeError('Failed to fetch'))
    case 'broken_off':
      return Object.assign(answer(''), { json: () => Promise.reject(new TypeError('network error')) })
    case 'e400_key':
      return googleError('API key not valid. Please pass a valid API key.', 'API_KEY_INVALID')
    case 'e400_expired':
      return googleError('API key expired. Please renew the API key.', 'API_KEY_INVALID')
    case 'e400':
      return googleError('Invalid JSON payload received.', 'BAD_REQUEST')
    case 'e400_place':
      return googleError('User location is not supported for the API use.', 'FAILED_PRECONDITION')
    case 'e400_stalled':
      return Object.assign(googleError('', ''), { text: never })
    case 'not_json':
      return answer('sorry')
    case 'no_text':
      return new Response('{}')
    default:
      return new Response('x', { status: Number(kind.slice(1)) })
  }
}

function fakeFetch(kinds: readonly Kind[]) {
  let asked = 0
  const f = vi.fn(() => Promise.resolve(reply(kinds[asked++] ?? 'ok')))
  return { fetchImpl: f as unknown as typeof fetch, asked: () => asked }
}

interface Pattern {
  kinds: Kind[]
  requests: number
  stop: GeminiStop | null
}

/** Short rows of silence, each ended by an answer; then the stop, if any; then anything, which must never be asked for. */
function makePatterns(count: number): Pattern[] {
  const rng = createRng(20261229)
  const pick = <T>(xs: readonly T[]): T => xs[Math.floor(rng() * xs.length)]!
  const some = (n: number, from: readonly Kind[]) => Array.from({ length: n }, () => pick(from))
  const all: readonly Kind[] = ['ok', 'ok', ...AWAY, ...KEY_REFUSED, 'e404', ...ODD]
  const seen = new Map<string, Pattern>()
  while (seen.size < count) {
    const kinds: Kind[] = []
    for (let n = Math.floor(rng() * 4); n > 0; n--) kinds.push(...some(Math.floor(rng() * 3), AWAY), pick(['ok', 'ok', ...ODD]))
    const how = pick(['no_answer', 'key_refused', 'unknown_model', null] as const)
    if (how === 'no_answer') kinds.push(...some(3, AWAY))
    else kinds.push(...some(Math.floor(rng() * 3), AWAY))
    if (how === 'key_refused') kinds.push(pick(KEY_REFUSED))
    if (how === 'unknown_model') kinds.push('e404')
    const requests = kinds.length
    if (how) kinds.push(...some(1 + Math.floor(rng() * 5), all))
    if (kinds.length) seen.set(kinds.join(), { kinds, requests, stop: how })
  }
  return [...seen.values()]
}

const scenario = getScenario('seed-01')
const persona = getPersona('cooperative')
const transcriptP = simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1 })

afterEach(() => vi.useRealTimers())

describe('a run stops asking a Gemini that does not answer', () => {
  it('1,200 patterns of answers and failures: exact requests, results and one message', async () => {
    const t = await transcriptP
    const patterns = makePatterns(1200)
    expect(new Set(patterns.map((p) => p.kinds.join())).size).toBe(1200)
    for (const stop of ['no_answer', 'key_refused', 'unknown_model', null]) expect(patterns.filter((p) => p.stop === stop).length).toBeGreaterThan(200)
    const wrong: string[] = []
    await Promise.all(
      patterns.map(async (p, number) => {
        const f = fakeFetch(p.kinds)
        const stops: GeminiStop[] = []
        const opts = { apiKey: KEY, timeoutMs: 5, fetchImpl: f.fetchImpl, guard: new GeminiGuard((why) => stops.push(why)) }
        const caller = createGeminiCaller(persona, scenario, opts, createScriptedCaller(persona, scenario, createRng(1)))
        const got: boolean[] = []
        for (let i = 0; i < p.kinds.length; i++) {
          if ((i + number) % 3 === 0) {
            const before = caller.fallbacks
            await caller.propose({ turns: t.turns.slice(0, 1) } as Parameters<typeof caller.propose>[0])
            got.push(caller.fallbacks === before)
          } else got.push((await geminiJudge(t, scenario, 'tone', opts)).source === 'gemini')
        }
        const want = p.kinds.map((kind, i) => i < p.requests && kind === 'ok')
        if (f.asked() !== p.requests || got.join() !== want.join() || stops.join() !== (p.stop ?? '')) wrong.push(`${p.kinds} asked ${f.asked()}, stops ${stops}`)
      }),
    )
    expect(wrong).toEqual([])
  }, 60_000)

  it('once stopped, the results are those of the built-in checks', async () => {
    const t = await transcriptP
    const f = fakeFetch(['e500', 'e500', 'e500'])
    const all = await geminiJudgeAll(t, scenario, { apiKey: KEY, fetchImpl: f.fetchImpl, guard: new GeminiGuard() })
    expect(f.asked()).toBe(3)
    expect(all.map((j) => [j.judge, j.score, j.source])).toEqual(runPreviewJudges(t, scenario).map((j) => [j.judge, j.score, j.source]))
  })

  it('requests at the same time: none starts after the stop, and it is said once', async () => {
    const f = fakeFetch(Array<Kind>(50).fill('network'))
    const stops: GeminiStop[] = []
    const opts = { apiKey: KEY, fetchImpl: f.fetchImpl, guard: new GeminiGuard((why) => stops.push(why)) }
    const ask = () => geminiJson('x', {}, opts).catch((e: GeminiError) => e.kind)
    await Promise.all(Array.from({ length: 5 }, ask))
    expect(f.asked()).toBe(5)
    expect(new Set(await Promise.all(Array.from({ length: 20 }, ask)))).toEqual(new Set(['stopped']))
    expect(f.asked()).toBe(5)
    expect(stops).toEqual(['no_answer'])
  })

  it('an answer that comes after the stop does not start it again', async () => {
    let late: (r: Response) => void = () => {}
    const guard = new GeminiGuard()
    const slow = geminiJson('x', {}, { apiKey: KEY, guard, fetchImpl: (() => new Promise<Response>((r) => (late = r))) as unknown as typeof fetch })
    await geminiJson('x', {}, { apiKey: KEY, guard, fetchImpl: fakeFetch(['e403']).fetchImpl }).catch(() => {})
    late(answer('{}'))
    await slow
    expect(guard.stopped).toBe('key_refused')
  })

  it('a 400 whose text never comes is a timeout, also when the browser ends it first', async () => {
    const f = (async (_: string, init: RequestInit) => {
      const cut = new Promise<never>((_ok, no) => init.signal!.addEventListener('abort', () => no(new DOMException('Aborted', 'AbortError'))))
      return Object.assign(googleError('', ''), { text: () => cut })
    }) as unknown as typeof fetch
    await expect(geminiJson('x', {}, { apiKey: KEY, timeoutMs: 5, fetchImpl: f })).rejects.toMatchObject({ kind: 'timeout', outcome: 'no_answer' })
  })

  it('without a guard every call is asked, as when a key is tested', async () => {
    const f = fakeFetch(Array<Kind>(6).fill('e403'))
    for (let i = 0; i < 6; i++) await geminiJson('x', {}, { apiKey: KEY, fetchImpl: f.fetchImpl }).catch(() => {})
    expect(f.asked()).toBe(6)
  })

  it('the messages', () => {
    expect(geminiStopNote('no_answer')).toBe('Gemini did not answer 3 times in a row. The rest of this run uses the built-in checks.')
    expect(geminiStopNote('key_refused')).toBe('Google refused the key. The rest of this run uses the built-in checks.')
    expect(geminiStopNote('unknown_model')).toBe('Google does not know this AI model. The rest of this run uses the built-in checks.')
    expect(geminiStopNote('key_removed')).toBe('The key was removed. The rest of this run uses the built-in checks.')
  })
})
