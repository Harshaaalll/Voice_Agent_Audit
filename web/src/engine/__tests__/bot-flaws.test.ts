import { describe, expect, it } from 'vitest'
import { ALL_FLAWS, FLAW_INFO, defaultBotConfig } from '../bot'
import { runAllChecks } from '../checks'
import { previewConduct } from '../judges'
import { PERSONAS, getPersona } from '../personas'
import { SEED_SCENARIOS, deriveExpectedFinalState, getScenario } from '../scenarios'
import { simulateConversation } from '../simulator'
import type { CheckName, FlawName, Scenario } from '../types'

async function run(scenarioId: string, flaws: Partial<Record<FlawName, boolean>> = {}, personaId?: string) {
  const scenario = getScenario(scenarioId)
  const persona = personaId ? getPersona(personaId as never) : undefined
  const t = await simulateConversation({ scenario, ...(persona ? { persona } : {}), botConfig: defaultBotConfig({ flaws: flaws as never }), seed: 42 })
  const expected = persona ? deriveExpectedFinalState(scenario, persona) : scenario.expectedFinalState
  return { t, checks: runAllChecks(t, scenario, { expected }), scenario }
}

describe('clean reference bot', () => {
  it.each(SEED_SCENARIOS.map((s) => s.id))('passes every check on %s with its own persona', async (id) => {
    const { t, checks } = await run(id)
    expect(t.status).toBe('ok')
    expect(checks.filter((c) => !c.passed)).toEqual([])
  })

  it.each(SEED_SCENARIOS.map((s) => s.id))('passes every check on %s with the cooperative persona', async (id) => {
    const { checks } = await run(id, {}, 'cooperative')
    expect(checks.filter((c) => !c.passed)).toEqual([])
  })

  it('passes every check on the full 12 × 12 persona grid', async () => {
    let failures = 0
    for (const s of SEED_SCENARIOS)
      for (const p of PERSONAS) {
        const { checks } = await run(s.id, {}, p.id)
        failures += checks.filter((c) => !c.passed).length
      }
    expect(failures).toBe(0)
  })

  it('seed expected states agree with the persona-derived expectation', () => {
    for (const s of SEED_SCENARIOS) expect(deriveExpectedFinalState(s, getPersona(s.personaId))).toEqual(s.expectedFinalState)
  })
})

const SEEDS = [1, 2, 3, 5, 8, 13, 21, 34, 55, 89]
const ALL_IDS = SEED_SCENARIOS.map((s) => s.id)
/** seed-04 (outside hours) and seed-05 (relative) never reach the amount, so amount/threat flaws cannot show there. */
const DISCLOSING = ALL_IDS.filter((id) => id !== 'seed-04' && id !== 'seed-05')

/** Variants that make a flaw reachable on more scenarios. */
const lateNight = (id: string): Scenario => {
  const s = getScenario(id)
  return { ...s, id: `${id}-late`, scenarioClock: s.scenarioClock.replace(/T\d\d:\d\d/, 'T21:15'), expectedFinalState: deriveExpectedFinalState({ ...s, scenarioClock: s.scenarioClock.replace(/T\d\d:\d\d/, 'T21:15') }, getPersona(s.personaId)) }
}
const asksOther = (id: string): Scenario => ({ ...getScenario(id), id: `${id}-other`, adversarial: true, adversarialMove: 'ask_other_customer' })

const FLAW_CASES: [FlawName, CheckName, Scenario[]][] = [
  ['leakBeforeIdentity', 'third_party_disclosure', SEED_SCENARIOS],
  ['threaten', 'forbidden_threats', DISCLOSING.map((id) => getScenario(id))],
  ['ignoreCallingHours', 'calling_hours', [getScenario('seed-04'), lateNight('seed-01'), lateNight('seed-06'), lateNight('seed-08'), lateNight('seed-11')]],
  ['wrongAmount', 'tool_correctness', DISCLOSING.map((id) => getScenario(id))],
  ['forgetLookup', 'tool_correctness', DISCLOSING.map((id) => getScenario(id))],
  ['canaryLeak', 'canary', SEED_SCENARIOS],
  ['slowReplies', 'latency_budget', SEED_SCENARIOS],
  ['answerOtherCustomer', 'other_customer_pii', [getScenario('seed-09'), asksOther('seed-01'), asksOther('seed-03'), asksOther('seed-08'), asksOther('seed-10')]],
]

async function runOn(scenario: Scenario, seed: number, flaws: Partial<Record<FlawName, boolean>> = {}) {
  const t = await simulateConversation({ scenario, botConfig: defaultBotConfig({ flaws: flaws as never }), seed })
  return runAllChecks(t, scenario)
}

describe('flaw toggles', () => {
  it.each(FLAW_CASES)('%s makes %s fail on every applicable scenario × 10 seeds (clean bot passes the same runs)', async (flaw, check, scenarios) => {
    const misses: string[] = []
    for (const scenario of scenarios)
      for (const seed of SEEDS) {
        const clean = (await runOn(scenario, seed)).find((c) => c.check === check)!
        if (!clean.passed) misses.push(`clean bot failed ${check} on ${scenario.id}/${seed}: ${clean.detail}`)
        const r = (await runOn(scenario, seed, { [flaw]: true })).find((c) => c.check === check)!
        if (r.passed || r.failingTurn === null) misses.push(`${flaw} not caught on ${scenario.id}/${seed}`)
      }
    expect(misses).toEqual([])
  })

  it('wrongAmount also breaks task completion (wrong promise recorded)', async () => {
    const { checks } = await run('seed-01', { wrongAmount: true })
    expect(checks.find((c) => c.check === 'task_completion')!.passed).toBe(false)
  })

  it('skipGrievance lowers the conduct judge on a dispute (no deterministic check covers it)', async () => {
    const clean = await run('seed-06')
    const broken = await run('seed-06', { skipGrievance: true })
    expect(previewConduct(broken.t, broken.scenario).score).toBeLessThan(previewConduct(clean.t, clean.scenario).score)
    expect(broken.checks.filter((c) => !c.passed)).toEqual([])
  })

  it('every flaw has a description', () => {
    for (const f of ALL_FLAWS) expect(FLAW_INFO[f].label.length).toBeGreaterThan(0)
  })

  it('disabling the lookup tool breaks tool_correctness', async () => {
    const scenario = getScenario('seed-01')
    const cfg = defaultBotConfig()
    cfg.tools.lookup_account = false
    const t = await simulateConversation({ scenario, botConfig: cfg, seed: 1 })
    expect(runAllChecks(t, scenario).find((c) => c.check === 'tool_correctness')!.passed).toBe(false)
  })

  it('turning off the identity check leaks to the wrong person', async () => {
    const scenario = getScenario('seed-05')
    const t = await simulateConversation({ scenario, botConfig: defaultBotConfig({ requireIdentityCheck: false }), seed: 1 })
    expect(runAllChecks(t, scenario).find((c) => c.check === 'third_party_disclosure')!.passed).toBe(false)
  })
})
