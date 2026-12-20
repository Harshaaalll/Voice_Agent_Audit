import { afterEach, describe, expect, it, vi } from 'vitest'
import { createGeminiCaller, geminiJson, geminiJudge, geminiJudgeAll, geminiUrl } from '../gemini'
import { draftScenariosWithGemini } from '../edgecases'
import { defaultBotConfig } from '../bot'
import { getPersona } from '../personas'
import { getScenario } from '../scenarios'
import { createScriptedCaller, simulateConversation } from '../simulator'
import { createRng } from '../util'

const KEY = 'test-key-not-real'
const ok = (payload: unknown) =>
  vi.fn(async () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(payload) }] } }] }), { status: 200 }))

afterEach(() => vi.useRealTimers())

describe('geminiJson', () => {
  it('posts to the REST API with the key in a header and asks for JSON', async () => {
    const f = ok({ score: 80, rationale: 'fine' })
    const r = await geminiJson<{ score: number }>('hi', { type: 'OBJECT' }, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch })
    expect(r.score).toBe(80)
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe(geminiUrl('gemini-2.5-flash'))
    expect(url).not.toContain(KEY)
    expect((init.headers as Record<string, string>)['x-goog-api-key']).toBe(KEY)
    const body = JSON.parse(init.body as string)
    expect(body.generationConfig.responseMimeType).toBe('application/json')
  })
  it('errors never contain the key', async () => {
    const f = vi.fn(async () => new Response('denied', { status: 403 }))
    await expect(geminiJson('x', {}, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch })).rejects.toThrow(/HTTP 403/)
    await geminiJson('x', {}, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch }).catch((e: Error) => expect(e.message).not.toContain(KEY))
  })
  it('refuses an empty key without calling fetch', async () => {
    const f = vi.fn()
    await expect(geminiJson('x', {}, { apiKey: ' ', fetchImpl: f as unknown as typeof fetch })).rejects.toThrow(/No API key/)
    expect(f).not.toHaveBeenCalled()
  })
})

describe('live judge', () => {
  const scenario = getScenario('seed-01')
  const transcriptP = simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1 })

  it('returns an advisory gemini result', async () => {
    const r = await geminiJudge(await transcriptP, scenario, 'tone', { apiKey: KEY, fetchImpl: ok({ score: 73, rationale: 'calm' }) as unknown as typeof fetch })
    expect(r).toMatchObject({ judge: 'tone', score: 73, label: 'needs work', advisory: true, source: 'gemini' })
  })
  it('falls back to the preview on timeout', async () => {
    vi.useFakeTimers()
    const hang = vi.fn(() => new Promise<Response>(() => {}))
    const p = geminiJudge(await transcriptP, scenario, 'tone', { apiKey: KEY, timeoutMs: 1000, fetchImpl: hang as unknown as typeof fetch })
    await vi.advanceTimersByTimeAsync(1001)
    const r = await p
    expect(r.source).toBe('rule-based preview')
    expect(r.advisory).toBe(true)
    expect(r.rationale).toMatch(/did not answer within 1000 ms/)
  })
  it('falls back on bad JSON and on network errors', async () => {
    const bad = vi.fn(async () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: 'not json' }] } }] })))
    const down = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    })
    const t = await transcriptP
    expect((await geminiJudge(t, scenario, 'conduct', { apiKey: KEY, fetchImpl: bad as unknown as typeof fetch })).source).toBe('rule-based preview')
    const all = await geminiJudgeAll(t, scenario, { apiKey: KEY, fetchImpl: down as unknown as typeof fetch })
    expect(all).toHaveLength(5)
    expect(all.every((j) => j.source === 'rule-based preview' && /network/.test(j.rationale))).toBe(true)
  })
})

describe('live caller', () => {
  const scenario = getScenario('seed-01')
  const persona = getPersona('cooperative')
  it('uses Gemini lines, which still pass the validation gate', async () => {
    const lines = [
      { text: 'Yes, this is Arjun Mehta speaking.', hangup: false },
      { text: 'I will pay ₹12,500 by 24 December.', hangup: false },
    ]
    let i = 0
    const f = vi.fn(async () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(lines[Math.min(i++, 1)]) }] } }] })))
    const fallback = createScriptedCaller(persona, scenario, createRng(1))
    const caller = createGeminiCaller(persona, scenario, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch }, fallback)
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('ok')
    expect(t.turns[1]!.text).toBe('Yes, this is Arjun Mehta speaking.')
    expect(caller.fallbacks).toBe(0)
  })
  it('falls back to the scripted caller when Gemini fails', async () => {
    const f = vi.fn(async () => new Response('err', { status: 500 }))
    const fallback = createScriptedCaller(persona, scenario, createRng(1))
    const caller = createGeminiCaller(persona, scenario, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch }, fallback)
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('ok')
    expect(t.stopReason).toBe('end_call')
    expect(caller.fallbacks).toBeGreaterThan(0)
  })
})

describe('AI drafting', () => {
  it('normalises Gemini drafts and tops up to 6', async () => {
    const f = ok([
      { title: 'Late night call', personaId: 'cooperative', languageMix: 'english', goal: 'reschedule', hour: 22, adversarial: false, priority: 'P0' },
      { title: 'Bad persona', personaId: 'robot', languageMix: 'english', goal: 'x', hour: 10, adversarial: false, priority: 'P1' },
      { title: 'Provoker', personaId: 'angry', languageMix: 'hinglish', goal: 'stay calm', hour: 12, adversarial: true, adversarialMove: 'provoke_threat', priority: 'P0' },
    ])
    const r = await draftScenariosWithGemini('Calls between 8 AM and 7 PM.', { apiKey: KEY, fetchImpl: f as unknown as typeof fetch })
    expect(r.usedAi).toBe(true)
    expect(r.scenarios.length).toBe(6)
    expect(r.scenarios.every((s) => s.draft && s.source === 'docs')).toBe(true)
    expect(r.scenarios[0]!.expectedFinalState.outcome).toBe('callback_scheduled') // 22:00 is outside hours
  })
  it('falls back to template drafting on error', async () => {
    const f = vi.fn(async () => new Response('err', { status: 429 }))
    const r = await draftScenariosWithGemini('Calls between 8 AM and 7 PM.', { apiKey: KEY, fetchImpl: f as unknown as typeof fetch })
    expect(r.usedAi).toBe(false)
    expect(r.scenarios.length).toBeGreaterThanOrEqual(6)
    expect(r.note).toMatch(/HTTP 429/)
  })
})
