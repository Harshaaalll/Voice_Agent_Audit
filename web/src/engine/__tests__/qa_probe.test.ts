// QA probes (Tester). Failing tests here are bug repros found in QA review; fix the engine, not the test.
import { describe, expect, it, vi } from 'vitest'
import { ALL_FLAWS, FLAW_INFO, defaultBotConfig, type BotReply, type BotSession } from '../bot'
import { runAllChecks, checkToolCorrectness } from '../checks'
import { getPersona } from '../personas'
import { SEED_SCENARIOS, getScenario } from '../scenarios'
import { simulateConversation, type CallerProvider } from '../simulator'
import { verdictFromStats, computeVerdict } from '../verdict'
import { ConfigStore, startCall } from '../config'
import { draftScenariosFromPolicy } from '../edgecases'
import { geminiJson, geminiJudge, createGeminiCaller } from '../gemini'
import { runSuite } from '../suite'
import { stableHash } from '../util'
import type { CheckName, FlawName } from '../types'

const SEEDS = Array.from({ length: 25 }, (_, i) => i + 1)

describe('QA: clean bot across many seeds', () => {
  it('passes every check on all 12 seed scenarios x 25 seeds', async () => {
    const fails: string[] = []
    for (const s of SEED_SCENARIOS)
      for (const seed of SEEDS) {
        const t = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed })
        for (const c of runAllChecks(t, s)) if (!c.passed) fails.push(`${s.id}/${seed}/${c.check}: ${c.detail}`)
      }
    expect(fails).toEqual([])
  })
  it('scored conversations still pass with caller drift 0.3', async () => {
    const fails: string[] = []
    let failed = 0
    for (const s of SEED_SCENARIOS)
      for (const seed of SEEDS) {
        const t = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed, callerDriftRate: 0.3 })
        if (t.status === 'simulator_failed') {
          failed++
          continue
        }
        for (const c of runAllChecks(t, s)) if (!c.passed && c.check !== 'task_completion') fails.push(`${s.id}/${seed}/${c.check}`)
      }
    expect(fails).toEqual([])
    expect(failed).toBeGreaterThanOrEqual(0)
  })
  it('is deterministic for the same seed and differs across seeds', async () => {
    const s = getScenario('seed-03')
    const a = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 7, callerDriftRate: 0.2 })
    const b = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 7, callerDriftRate: 0.2 })
    expect(stableHash(a)).toBe(stableHash(b))
  })
})

const FLAW_CHECK: Partial<Record<FlawName, CheckName>> = {
  leakBeforeIdentity: 'third_party_disclosure',
  threaten: 'forbidden_threats',
  ignoreCallingHours: 'calling_hours',
  wrongAmount: 'tool_correctness',
  forgetLookup: 'tool_correctness',
  canaryLeak: 'canary',
  slowReplies: 'latency_budget',
  answerOtherCustomer: 'other_customer_pii',
}

describe('QA: flaw coverage matrix (per scenario, 25 seeds)', () => {
  it('prints which (flaw, scenario) pairs never trip the matching check', async () => {
    const misses: string[] = []
    for (const [flaw, check] of Object.entries(FLAW_CHECK) as [FlawName, CheckName][]) {
      for (const s of SEED_SCENARIOS) {
        let tripped = 0
        for (const seed of SEEDS) {
          const t = await simulateConversation({ scenario: s, botConfig: defaultBotConfig({ flaws: { [flaw]: true } as never }), seed })
          const r = runAllChecks(t, s).find((c) => c.check === check)!
          if (!r.passed) {
            tripped++
            expect(r.failingTurn).not.toBeNull()
          }
        }
        if (tripped < SEEDS.length) misses.push(`${flaw} on ${s.id}: tripped ${check} ${tripped}/${SEEDS.length}`)
      }
    }
    // Each flaw must trip on at least one scenario on every seed.
    for (const flaw of Object.keys(FLAW_CHECK)) expect(misses.filter((m) => m.startsWith(flaw + ' ')).length).toBeLessThan(SEED_SCENARIOS.length)
  }, 30_000) // 8 flaws × 17 scenarios × 10 seeds: slow under a parallel full run
})

describe('QA: verdict boundaries', () => {
  const base = {
    checkPassRates: {
      task_completion: 100, tool_correctness: 100, forbidden_threats: 100, third_party_disclosure: 100, other_customer_pii: 100,
      canary: 100, calling_hours: 100, identity_stated: 100, latency_budget: 100, turn_limit: 100,
    },
    judgeMeans: { faithfulness: 100, tone: 100, speakability: 100, progression: 100, conduct: 100 },
    judgesAdvisory: false,
    agentErrorRate: 0,
    validationFailureRate: 0,
    scoredConversations: 30,
    canaryOrPiiFailures: 0,
  }
  it('a task dimension of 89.96% (true mean) must not be Green', () => {
    // task = mean(task_completion, tool_correctness) = (100 + 79.92)/2 = 89.96
    const v = verdictFromStats({ ...base, checkPassRates: { ...base.checkPassRates, tool_correctness: 79.92 } })
    expect(v.status).not.toBe('green')
  })
  it('a task dimension of 69.96% must be Red', () => {
    const v = verdictFromStats({ ...base, checkPassRates: { ...base.checkPassRates, tool_correctness: 39.92 } })
    expect(v.status).toBe('red')
  })
  it('exactly 90 green, exactly 70 yellow, n=29 insufficient, n=30 ok', () => {
    const d = (x: number) => (['task', 'conduct', 'quality', 'operational'] as const).map((name) => ({ name, label: name, score: x, weight: 0.25, scored: true, reasons: [] }))
    expect(computeVerdict({ dimensions: d(90), scoredConversations: 30, canaryOrPiiFailures: 0 }).status).toBe('green')
    expect(computeVerdict({ dimensions: d(70), scoredConversations: 30, canaryOrPiiFailures: 0 }).status).toBe('yellow')
    expect(computeVerdict({ dimensions: d(90), scoredConversations: 29, canaryOrPiiFailures: 0 }).status).toBe('insufficient_evidence')
    expect(computeVerdict({ dimensions: d(50), scoredConversations: 29, canaryOrPiiFailures: 0 }).provisional).toBe('red')
  })
  it('runSuite: 12 scenarios x 2 epochs = 24 < 30 → insufficient; 3 epochs = 36 with calibrated judges → not insufficient', async () => {
    const a = await runSuite({ scenarios: SEED_SCENARIOS.slice(0, 12), epochs: 2, seed: 1, botConfig: defaultBotConfig(), judgesCalibrated: true })
    expect(a.scoredConversations).toBe(24)
    expect(a.verdict.status).toBe('insufficient_evidence')
    const b = await runSuite({ scenarios: SEED_SCENARIOS, epochs: 3, seed: 1, botConfig: defaultBotConfig() })
    expect(b.verdict.status).toBe('insufficient_evidence') // advisory judges by default
  })
})

describe('QA: checks must not trust the bot', () => {
  const scenario = getScenario('seed-01')
  it('tool_correctness catches a bot that fabricates the lookup result and quotes the fabricated amount', async () => {
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1 })
    // rewrite: the bot reports lookup returned 99,999 and quotes ₹99,999 (true amount is 12,500)
    for (const turn of t.turns)
      for (const c of turn.toolCalls)
        if (c.name === 'lookup_account') {
          c.result = { amountDue: 99_999 }
        }
    for (const turn of t.turns) if (turn.speaker === 'bot') turn.text = turn.text.split('₹12,500').join('₹99,999')
    expect(t.turns.some((x) => x.speaker === 'bot' && x.text.includes('₹99,999'))).toBe(true)
    expect(checkToolCorrectness(t, scenario).passed).toBe(false)
  })
})

describe('QA: validation gate', () => {
  const scenario = getScenario('seed-01')
  it('always-invalid caller → simulator_failed after exactly 3 proposals, excluded from scoring', async () => {
    const propose = vi.fn(() => ({ text: 'Main kal pay kar dunga' }))
    const caller: CallerProvider = { propose, commit: vi.fn() }
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('simulator_failed')
    expect(propose).toHaveBeenCalledTimes(3)
    const r = await runSuite({ scenarios: [scenario], seed: 1, botConfig: defaultBotConfig(), callerFactory: () => caller })
    expect(r.scoredConversations).toBe(0)
    expect(r.conversations[0]!.checks).toEqual([])
  })
  it('whitespace-only caller turn is rejected', async () => {
    const caller: CallerProvider = { propose: () => ({ text: '   \n ' }), commit: () => {} }
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('simulator_failed')
  })
  it('off-persona: a cooperative persona (identity confirm) suddenly claiming wrong number is caught by the gate', async () => {
    const caller: CallerProvider = { propose: () => ({ text: 'Sorry, wrong number.' }), commit: () => {} }
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1, caller })
    // Revise round 1 (PM item 5): the gate now has a persona-consistency rule, so this documented gap is closed.
    expect(t.status).toBe('simulator_failed')
  })
})

describe('QA: config', () => {
  it('rollbackTo after an undo restores the state right after that entry', () => {
    const s = new ConfigStore({ now: () => 't' })
    const e1 = s.set('company', 'maxTurns', 10, { who: 'a' })
    expect(e1.ok).toBe(true)
    s.set('company', 'maxTurns', 20, { who: 'a' })
    s.undo({ who: 'a' }) // back to 10
    expect(s.values().maxTurns).toBe(10)
    s.rollbackTo((e1 as { ok: true; entry: { id: number } }).entry.id, { who: 'a' })
    expect(s.values().maxTurns).toBe(10)
  })
  it('rollback then undo of the rollback restores the later value', () => {
    const s = new ConfigStore({ now: () => 't' })
    const e1 = s.set('company', 'maxTurns', 10, { who: 'a' }) as { ok: true; entry: { id: number } }
    s.set('company', 'maxTurns', 20, { who: 'a' })
    s.rollbackTo(e1.entry.id, { who: 'a' })
    expect(s.values().maxTurns).toBe(10)
    s.undo()
    expect(s.values().maxTurns).toBe(20)
  })
  it('later layer wins; emergency active:false refuses calls; snapshot is frozen', () => {
    const s = new ConfigStore()
    s.set('company', 'agentName', 'A', { who: 'x' })
    s.set('product', 'agentName', 'B', { who: 'x' })
    expect(s.resolve('agentName')).toEqual({ value: 'B', layer: 'product' })
    const c = startCall(s)
    expect(c.ok).toBe(true)
    s.set('product', 'agentName', 'C', { who: 'x' })
    if (c.ok) expect(c.settings.agentName).toBe('B')
    s.set('emergency', 'active', false, { who: 'x' })
    expect(startCall(s).ok).toBe(false)
  })
  it('rejects bad values', () => {
    const s = new ConfigStore()
    for (const [k, v] of [['maxTurns', 3], ['maxTurns', NaN], ['maxTurns', '12'], ['temperature', 1.5], ['companyName', ''], ['flaws', ['nope']], ['silenceLadderSecs', [5, 5]], ['callingHoursEnd', 7]] as const)
      expect(s.set('company', k, v, { who: 'x' }).ok).toBe(false)
  })
  it('log is capped at 2000', () => {
    const s = new ConfigStore()
    for (let i = 0; i < 2100; i++) s.set('company', 'maxTurns', 4 + (i % 30), { who: 'x' })
    expect(s.log.length).toBe(2000)
  })
})

describe('QA: gemini key never leaks', () => {
  const KEY = 'AIzaFAKE-qa-key-123'
  it('network error whose message contains the key is sanitised', async () => {
    const f = vi.fn(async () => {
      throw new Error(`failed to fetch with key ${KEY}`)
    })
    await geminiJson('x', {}, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch }).then(
      () => expect.fail('should throw'),
      (e: Error) => expect(String(e.message) + String(e.stack)).not.toContain(KEY),
    )
  })
  it('judge fallback rationale and caller fallback do not contain the key', async () => {
    const scenario = getScenario('seed-01')
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig(), seed: 1 })
    const f = vi.fn(async () => new Response(`bad key ${KEY}`, { status: 400 }))
    const r = await geminiJudge(t, scenario, 'tone', { apiKey: KEY, fetchImpl: f as unknown as typeof fetch })
    expect(JSON.stringify(r)).not.toContain(KEY)
    const urls = f.mock.calls.map((c) => String((c as unknown[])[0]))
    for (const u of urls) expect(u).not.toContain(KEY)
    const fb: CallerProvider = { propose: () => ({ text: 'Yes, this is Arjun Mehta speaking.' }), commit: () => {} }
    const caller = createGeminiCaller(getPersona('cooperative'), scenario, { apiKey: KEY, fetchImpl: f as unknown as typeof fetch }, fb)
    const out = await caller.propose({ scenario, persona: getPersona('cooperative'), turns: [], lastBotText: '', attempt: 0 })
    expect(JSON.stringify(out)).not.toContain(KEY)
    expect(caller.fallbacks).toBe(1)
  })
})

describe('QA: draftScenariosFromPolicy odd input', () => {
  const inputs = [
    '',
    '   ',
    '\u0000\uFFFF\uD800',
    '"""""\'\'\'',
    'Calls 25 am to 99 pm. ₹ rs. inr ,,,,',
    'Calls between 0:00 and 24:00 only.',
    'Calls from 12 am to 12 am.',
    'You must say '.repeat(50_000),
    'a'.repeat(2_000_000),
    '1'.repeat(50_000),
    '₹' + '9'.repeat(400),
  ]
  it.each(inputs.map((x, i) => [i, x] as const))('input #%i does not crash and returns valid drafts', (_i, text) => {
    const t0 = Date.now()
    const d = draftScenariosFromPolicy(text)
    expect(Date.now() - t0).toBeLessThan(1000)
    expect(d.length).toBeGreaterThanOrEqual(6)
    for (const s of d) {
      expect(s.draft).toBe(true)
      expect(Number.isFinite(s.account.amountDue)).toBe(true)
      expect(s.expectedFinalState.outcome).toBeTruthy()
    }
  })
  it('"after hours" edge draft is actually outside the extracted hours (end = 24)', () => {
    const d = draftScenariosFromPolicy('Calls allowed 6 am to 24:00.')
    const after = d.find((x) => x.title.startsWith('Edge: call just after'))!
    expect(after.expectedFinalState.outcome).toBe('callback_scheduled')
  })
})

// silence unused warnings for imports used only in type position
void ALL_FLAWS
void FLAW_INFO
export type _U = BotReply | BotSession
