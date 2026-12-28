// "Stop asking a failing Gemini" as the visitor meets it: in Test Studio and in Monitor. No real request is made.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { getKey, setKey } from '../app/keyStore'
import { createRng, defaultBotConfig, geminiStopNote, getScenario, type GeminiStop } from '../engine'
import { generateSampleCalls, runAudit } from '../features/monitor'
import { defaultSetup, filterOptions } from '../features/monitor/select'
import { SetupPanel } from '../features/monitor/SetupPanel'
import { VerdictCard } from '../features/studio/Results'
import { startRun } from '../features/studio/runner'
import { Studio } from '../features/studio/Studio'
import { initialStudioState, studioReducer } from '../features/studio/studioState'
import { staticController } from '../features/studio/useStudio'

const KEY = 'test-key-not-real'
const NOTE = geminiStopNote('no_answer')
const good = () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"score": 91, "rationale": "fine"}' }] } }] }))
const down = () => new Response('x', { status: 503 })
const count = (html: string, text: string) => html.split(text).length - 1

const fetchMock = vi.fn()
beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  vi.unstubAllGlobals()
  setKey(null)
})

const studioRun = async () => {
  const stops: GeminiStop[] = []
  const scenarios = [getScenario('seed-01'), getScenario('seed-02')]
  const config = defaultBotConfig()
  const result = await startRun({ personas: ['cooperative', 'angry'], scenarios, epochs: 1, config, apiKey: KEY, onGeminiStopped: (why) => stops.push(why) }).promise
  return { result, stops, config }
}

describe('Test Studio', () => {
  it('asks 3 times, says so once, and a new run asks again', async () => {
    fetchMock.mockImplementation(async () => down())
    const a = await studioRun()
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(a.stops).toEqual(['no_answer'])
    expect(a.result.conversations.flatMap((c) => c.judges)).toHaveLength(20)
    expect(a.result.conversations.flatMap((c) => c.judges).every((j) => j.source === 'rule-based preview')).toBe(true)
    fetchMock.mockImplementation(async () => good())
    const b = await studioRun()
    expect(fetchMock).toHaveBeenCalledTimes(3 + 20)
    expect(b.stops).toEqual([])
    expect(JSON.stringify([a, b])).not.toContain(KEY)
  })

  it('a refused key is asked once', async () => {
    fetchMock.mockImplementation(async () => new Response('x', { status: 403 }))
    expect((await studioRun()).stops).toEqual(['key_refused'])
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('shows the message during and after the run, not in the next one, and never for another run', async () => {
    const { result, config } = await studioRun()
    const start = (id: number) => ({ type: 'runStarted', id, total: 4, configHash: 'x', config, mode: 'live' }) as const
    const page = (s: ReturnType<typeof initialStudioState>) => renderToString(h(Studio, { ctl: staticController(s) }))
    let s = studioReducer(initialStudioState(), start(1))
    expect(page(s)).not.toContain(NOTE)
    expect(studioReducer(s, { type: 'geminiStopped', id: 7, why: 'no_answer' })).toBe(s)
    s = studioReducer(s, { type: 'geminiStopped', id: 1, why: 'no_answer' })
    expect(count(page(s), NOTE)).toBe(1)
    s = studioReducer(s, { type: 'runDone', id: 1, result })
    expect(count(page(s), NOTE)).toBe(1)
    const next = studioReducer(s, start(2))
    expect(page(next)).not.toContain(NOTE)
    expect(count(page(studioReducer(next, { type: 'runStopped', id: 2 })), NOTE)).toBe(1) // the old run is back
  })

  it('judges that changed half way are not all called live', async () => {
    let asked = 0
    fetchMock.mockImplementation(async () => (asked++ < 5 ? good() : down()))
    const { result } = await studioRun()
    expect(fetchMock).toHaveBeenCalledTimes(8)
    const html = renderToString(h(VerdictCard, { result, running: false, progress: '' })).replace(/<!-- -->/g, '')
    expect(count(html, '· Live + rule-based ·')).toBe(5)
  })
})

describe('Monitor', () => {
  const setup = { ...defaultSetup(), useGemini: true }
  it('asks 3 times, says so once, keeps every result, and a new run asks again', async () => {
    const calls = (await generateSampleCalls()).slice(0, 12)
    const plain = await runAudit(calls, defaultSetup())
    fetchMock.mockImplementation(async () => down())
    const stops: GeminiStop[] = []
    const opts = { geminiKey: KEY, onGeminiStopped: (why: GeminiStop) => stops.push(why) }
    const audits = await runAudit(calls, setup, opts)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(stops).toEqual(['no_answer'])
    const scores = (xs: typeof audits) => xs.map((a) => a.judges.map((j) => [j.judge, j.score, j.source]))
    expect(scores(audits)).toEqual(scores(plain))
    await runAudit(calls, setup, opts)
    expect(fetchMock).toHaveBeenCalledTimes(6)
  })

  it('shows the message next to the run', () => {
    const nothing = () => {}
    const props = { setup, onChange: nothing, options: filterOptions([]), eligible: 0, selected: 0, hasKey: true, progress: null, onRun: nothing, onStop: nothing, disabled: false }
    for (const running of [true, false]) {
      expect(count(renderToString(h(SetupPanel, { ...props, running, geminiStopped: 'no_answer' })), NOTE)).toBe(1)
      expect(renderToString(h(SetupPanel, { ...props, running, geminiStopped: null }))).not.toContain(NOTE)
    }
  })
})

/** What the visitor does while request number `at` is on its way, and what Gemini answered up to then. */
interface Moment {
  where: 'studio' | 'monitor'
  act: 'remove' | 'replace' | 'renew' | 'stop'
  at: number
  answers: boolean[]
}

/** Never 3 failures in a row, so only the visitor can end it. */
function makeMoments(count: number): Moment[] {
  const rng = createRng(20261230)
  const pick = <T>(xs: readonly T[]): T => xs[Math.floor(rng() * xs.length)]!
  const seen = new Map<string, Moment>()
  while (seen.size < count) {
    const where = pick(['studio', 'monitor'] as const)
    const act = pick(where === 'studio' ? (['remove', 'replace', 'renew'] as const) : (['remove', 'replace', 'renew', 'stop'] as const))
    const at = 1 + Math.floor(rng() * (where === 'studio' ? 20 : 50))
    const answers: boolean[] = []
    while (answers.length < at) answers.push(rng() < 0.7 || (answers.length > 1 && !answers.at(-1) && !answers.at(-2)))
    const one = { where, act, at, answers }
    seen.set(JSON.stringify(one), one)
  }
  return [...seen.values()]
}

describe('the visitor ends the use of Gemini during a run', () => {
  it('1,000 moments: no request starts after it, the built-in checks go on, and it is said once', async () => {
    const moments = makeMoments(1000)
    expect(new Set(moments.map((m) => JSON.stringify(m))).size).toBe(1000)
    const calls = (await generateSampleCalls()).slice(0, 12)
    const setup = { ...defaultSetup(), useGemini: true }
    const wrong: string[] = []
    for (const m of moments) {
      setKey(KEY)
      let asked = 0
      let stopped = false
      fetchMock.mockReset()
      fetchMock.mockImplementation(async () => {
        const mine = ++asked
        if (mine === m.at) {
          if (m.act === 'stop') stopped = true
          else if (m.act === 'replace') setKey('another-key-not-real')
          else setKey(null)
          if (m.act === 'renew') setKey(KEY)
        }
        return m.answers[mine - 1] ? good() : down()
      })
      const stops: GeminiStop[] = []
      const onGeminiStopped = (why: GeminiStop) => stops.push(why)
      const judged =
        m.where === 'monitor'
          ? await runAudit(calls, setup, { geminiKey: getKey(), onGeminiStopped, shouldStop: () => stopped, yieldFn: async () => {} })
          : (await startRun({ personas: ['cooperative', 'angry'], scenarios: [getScenario('seed-01'), getScenario('seed-02')], epochs: 1, config: defaultBotConfig(), apiKey: getKey(), onGeminiStopped }).promise)
              .conversations
      const wantCalls = m.act === 'stop' ? Math.ceil(m.at / 5) : m.where === 'monitor' ? 12 : 4
      const all = judged.every((c) => c.judges.length === 5)
      const live = judged.flatMap((c) => c.judges.map((j) => j.source === 'gemini'))
      const rightKind = all && live.every((x, i) => x === (m.answers[i] ?? false))
      if (asked !== m.at || judged.length !== wantCalls || !rightKind || stops.join() !== (m.act === 'stop' ? '' : 'key_removed'))
        wrong.push(`${m.where} ${m.act} at ${m.at}: asked ${asked}, ${judged.length} calls, stops ${stops}, kinds ${rightKind}`)
    }
    expect(wrong).toEqual([])
  }, 120_000)

  it('says nothing when the key goes after the run, or when the run does not use it', async () => {
    fetchMock.mockImplementation(async () => good())
    const stops: GeminiStop[] = []
    const onGeminiStopped = (why: GeminiStop) => stops.push(why)
    const calls = (await generateSampleCalls()).slice(0, 2)
    setKey(KEY)
    await runAudit(calls, { ...defaultSetup(), useGemini: true }, { geminiKey: KEY, onGeminiStopped })
    await studioRun()
    setKey(null)
    setKey(KEY)
    await runAudit(calls, defaultSetup(), { geminiKey: KEY, onGeminiStopped, yieldFn: async () => setKey(null) })
    expect(stops).toEqual([])
  })
})
