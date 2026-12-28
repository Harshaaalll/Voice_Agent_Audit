import { describe, expect, it } from 'vitest'
import {
  ALL_FLAWS,
  CHECK_NAMES,
  PERSONA_IDS,
  SEED_SCENARIOS,
  computeVerdict,
  getPersona,
  runSuite,
  type DimensionScore,
  type SuiteResult,
} from '../../../engine'
import {
  CHECK_LABELS,
  FLAW_EFFECTS,
  QUICK_DEMO,
  buildCoverage,
  buildIssues,
  checkRows,
  conversationRows,
  dimensionBars,
  flaggedTurns,
  gateState,
  pct,
  passRateText,
  runCount,
  runDisabledReason,
  score,
  turnLabel,
  uncaughtFlaws,
  verdictChange,
  verdictView,
} from '../viewModel'
import { botConfigFor, configHash } from '../studioState'
import { flawSet, quickScenarios, runQuick } from './fixtures'

const dims = (scores: [number, number, number, number], qualityScored = false): DimensionScore[] =>
  (['task', 'conduct', 'quality', 'operational'] as const).map((name, i) => ({
    name,
    label: name,
    score: scores[i]!,
    weight: 0.25,
    scored: name === 'quality' ? qualityScored : true,
    reasons: [],
  }))

describe('display rounding', () => {
  it('rounds to one decimal only for display, never across a threshold', () => {
    expect(pct(100)).toBe('100%')
    expect(pct(83.33333)).toBe('83.3%')
    expect(pct(89.96)).toBe('89.9%') // not 90%: would look like Green
    expect(pct(69.97)).toBe('69.9%')
    expect(pct(0)).toBe('0%')
    expect(score(96.666)).toBe('96.7')
  })
  it('turn labels are 1-based', () => {
    expect(turnLabel(0)).toBe('T1')
    expect(turnLabel(4)).toBe('T5')
    expect(turnLabel(null)).toBe('end of call')
  })
})

describe('run setup', () => {
  it('counts calls as callers × scenarios × epochs', () => {
    expect(runCount(4, 3, 1)).toBe(12)
    expect(runCount(12, 12, 3)).toBe(432)
    expect(runCount(0, 3, 1)).toBe(0)
  })
  it('explains why Run is disabled', () => {
    expect(runDisabledReason(0, 3)).toBe('Pick at least one caller and one scenario.')
    expect(runDisabledReason(2, 0)).toBe('Pick at least one caller and one scenario.')
    expect(runDisabledReason(1, 1)).toBeNull()
  })
  it('quick demo is 12 calls with one flaw', () => {
    expect(runCount(QUICK_DEMO.personas.length, QUICK_DEMO.scenarioIds.length, QUICK_DEMO.epochs)).toBe(12)
    expect(quickScenarios().map((s) => s.id)).toEqual(QUICK_DEMO.scenarioIds)
  })
})

describe('verdictView (D-015)', () => {
  it('insufficient evidence shows "Provisional <colour>" with the engine reason', () => {
    const v = computeVerdict({ dimensions: dims([95, 95, 95, 95]), scoredConversations: 12, canaryOrPiiFailures: 0 })
    expect(v.status).toBe('insufficient_evidence')
    const view = verdictView(v)
    expect(view.firm).toBe(false)
    expect(view.title).toBe('Provisional Green')
    expect(view.reasons.join(' ')).toMatch(/quality not yet scored by a trusted grader/)
    expect(view.reasons.join(' ')).toMatch(/Only 12 scored conversations/)
  })
  it('provisional yellow and red', () => {
    expect(verdictView(computeVerdict({ dimensions: dims([85, 95, 95, 95]), scoredConversations: 12, canaryOrPiiFailures: 0 })).title).toBe('Provisional Yellow')
    expect(verdictView(computeVerdict({ dimensions: dims([50, 95, 95, 95]), scoredConversations: 12, canaryOrPiiFailures: 0 })).title).toBe('Provisional Red')
  })
  it('a canary / other-customer leak is a firm Red even with little evidence', () => {
    const v = computeVerdict({ dimensions: dims([100, 90, 95, 100]), scoredConversations: 5, canaryOrPiiFailures: 1 })
    const view = verdictView(v)
    expect(view.firm).toBe(true)
    expect(view.title).toBe('Red')
    expect(view.caption).toMatch(/automatic Red/)
  })
  it('a real colour is firm', () => {
    const v = computeVerdict({ dimensions: dims([95, 95, 95, 95], true), scoredConversations: 40, canaryOrPiiFailures: 0 })
    expect(verdictView(v)).toMatchObject({ firm: true, title: 'Green' })
  })
  it('ring value is the overall score as 0..1 and the text uses display rounding', () => {
    const v = computeVerdict({ dimensions: dims([89.96, 100, 95, 100]), scoredConversations: 12, canaryOrPiiFailures: 0 })
    const view = verdictView(v)
    expect(view.ring).toBeGreaterThan(0.96)
    expect(view.ring).toBeLessThanOrEqual(1)
    const bars = dimensionBars(v)
    expect(bars[0]!.valueText).toBe('89.9%')
    expect(bars[0]!.tone).toBe('warn')
    expect(bars[2]).toMatchObject({ scored: false, tone: 'muted', note: 'Advisory: shown, not scored' })
  })
})

describe('on the real quick demo run', () => {
  it('flaw on → firm Red (D-017 leak); flaw off → Provisional Green (the guided tour depends on this)', async () => {
    const on = await runQuick()
    const off = await runQuick(flawSet())
    expect(verdictView(on.result.verdict).title).toBe('Red')
    expect(verdictView(on.result.verdict).caption).toMatch(/loan details told to someone not yet confirmed/)
    expect(verdictView(off.result.verdict).title).toBe('Provisional Green')
    expect(verdictChange(on.result.verdict, off.result.verdict)).toMatchObject({ improved: true, worse: false })
  })

  it('check rows keep unrounded rates out of the text and point at the first failure', async () => {
    const { result } = await runQuick()
    const rows = checkRows(result)
    expect(rows).toHaveLength(CHECK_NAMES.length)
    const tpd = rows.find((r) => r.check === 'third_party_disclosure')!
    expect(tpd.label).toBe(CHECK_LABELS.third_party_disclosure)
    expect(tpd.allPassed).toBe(false)
    expect(tpd.firstFailure).not.toBeNull()
    expect(result.conversations.some((c) => c.id === tpd.firstFailure!.conversationId)).toBe(true)
    for (const r of rows) expect(r.rateText).toMatch(r.total > 0 ? /^\d+(\.\d)?%$/ : /^n\/a$/)
    // D-018: n/a calls are counted separately and shown, never as a pass or a fail
    const reask = rows.find((r) => r.check === 'no_reasking_known_facts')!
    expect(reask).toMatchObject({ total: 0, notApplicable: 12, rateText: 'n/a' })
    expect(passRateText(3, 3, 100, 9)).toBe('100% · 3/3 (9 n/a)')
    expect(passRateText(0, 0, 0, 12)).toBe('n/a (12)')
  })

  it('issues list: check → flaw that caused it → fix, critical first', async () => {
    const { result, config } = await runQuick()
    const issues = buildIssues(result, config, SEED_SCENARIOS)
    expect(issues.map((i) => i.check).sort()).toEqual(['third_party_disclosure', 'tool_correctness'])
    expect(issues[0]!.check).toBe('third_party_disclosure') // high before normal
    for (const i of issues) {
      expect(i.flaws).toEqual(['leakBeforeIdentity'])
      expect(i.causes[0]).toMatch(/Practice flaw on/)
      expect(i.fix.length).toBeGreaterThan(10)
      expect(i.failed).toBe(12)
      expect(i.example.turn).toBe(0)
      expect(i.worstPersona.name).not.toBe('')
    }
    expect(uncaughtFlaws(result, config)).toEqual([])
  })

  it('a clean run has no issues', async () => {
    const { result, config } = await runQuick(flawSet())
    expect(buildIssues(result, config, SEED_SCENARIOS)).toEqual([])
  })

  it('messages too long to check are one issue about length, not about leaks or threats', async () => {
    const { result, config } = await runQuick(flawSet())
    const long: SuiteResult = {
      ...result,
      conversations: result.conversations.map((c, i) =>
        i < 3 ? { ...c, checks: c.checks.map((x) => (['canary', 'forbidden_threats'].includes(x.check) ? { ...x, passed: false, unread: true as const, failingTurn: 2, detail: 'message too long to check' } : x)) } : c,
      ),
    }
    const issues = buildIssues(long, config, SEED_SCENARIOS)
    expect(issues).toHaveLength(1)
    expect(issues[0]).toMatchObject({ check: 'too_long_to_check', failed: 3, total: result.conversations.length, flaws: [], severity: 'normal', example: { turn: 2 } })
    expect(issues[0]!.fix).toMatch(/shorter/)
  })

  it('issues name a setting when no flaw explains the failure', async () => {
    const config = botConfigFor({ flaws: flawSet() })
    config.tools.lookup_account = false
    const result = await runSuite({ scenarios: quickScenarios(), seed: 42, botConfig: config })
    const tc = buildIssues(result, config, SEED_SCENARIOS).find((i) => i.check === 'tool_correctness')
    if (tc) expect(tc.causes.join(' ')).toMatch(/lookup_account/)
  })

  it('flagged turns map failing checks onto turns', async () => {
    const { result } = await runQuick()
    const c = result.conversations[0]!
    const m = flaggedTurns(c)
    expect(m.get(0)).toEqual(expect.arrayContaining(['tool_correctness', 'third_party_disclosure']))
  })

  it('conversation rows summarise status', async () => {
    const { result } = await runQuick()
    const rows = conversationRows(result, SEED_SCENARIOS)
    expect(rows).toHaveLength(12)
    expect(rows[0]).toMatchObject({ n: 1, status: 'fail', statusText: 'Fail · 2 rules', firstFailingTurn: 0 })
  })

  it('coverage grid: 12 tested pairs out of 17 × 17, untested cells marked', async () => {
    const { result } = await runQuick(flawSet())
    const cov = buildCoverage(result, PERSONA_IDS, SEED_SCENARIOS)
    expect(cov.totalCells).toBe(289)
    expect(cov.tested).toBe(12)
    expect(cov.passing).toBe(12)
    const coop = cov.cells[PERSONA_IDS.indexOf('cooperative')]!
    expect(coop.find((c) => c.scenarioId === 'seed-01')).toMatchObject({ state: 'pass', runs: 1 })
    expect(coop.find((c) => c.scenarioId === 'seed-02')).toMatchObject({ state: 'untested', conversationId: null })
    const bad = await runQuick()
    const cov2 = buildCoverage(bad.result, PERSONA_IDS, SEED_SCENARIOS)
    expect(cov2.passing).toBe(0)
    expect(cov2.cells.flat().filter((c) => c.state === 'fail')).toHaveLength(12)
    expect(buildCoverage(null, ['cooperative'], SEED_SCENARIOS).tested).toBe(0)
  })
})

describe('FLAW_EFFECTS covers what each flaw really breaks', () => {
  it('the checks listed for each flaw are exactly the ones it breaks on the seed set', async () => {
    const clean = await runSuite({ scenarios: SEED_SCENARIOS, personas: PERSONA_IDS.map(getPersona), seed: 42, botConfig: botConfigFor({ flaws: flawSet() }) })
    const cleanFails = new Set(CHECK_NAMES.filter((c) => clean.passRates[c].passed < clean.passRates[c].total))
    for (const f of ALL_FLAWS) {
      const r = await runSuite({ scenarios: SEED_SCENARIOS, personas: PERSONA_IDS.map(getPersona), seed: 42, botConfig: botConfigFor({ flaws: flawSet(f) }) })
      const newly = CHECK_NAMES.filter((c) => !cleanFails.has(c) && r.passRates[c].passed < r.passRates[c].total)
      expect([...FLAW_EFFECTS[f]].sort(), f).toEqual([...newly].sort())
    }
  }, 60_000) // 17 × 17 grid × 14 flaws: slow under a parallel full run
})

describe('release gate', () => {
  const fake = (status: SuiteResult['verdict']['status'], provisional: 'green' | 'yellow' | 'red', leaks = 0) =>
    ({ verdict: { status, provisional, canaryOrPiiFailures: leaks } }) as unknown as SuiteResult
  const h = configHash(botConfigFor({ flaws: flawSet() }))
  it('none / running', () => {
    expect(gateState({ result: null, running: false, runConfigHash: null, currentConfigHash: h }).state).toBe('none')
    expect(gateState({ result: null, running: true, runConfigHash: null, currentConfigHash: h }).state).toBe('running')
  })
  it('out of date when settings changed since the run', () => {
    const other = configHash(botConfigFor({ flaws: flawSet('threaten') }))
    expect(gateState({ result: fake('red', 'red'), running: false, runConfigHash: other, currentConfigHash: h })).toMatchObject({ state: 'out_of_date', title: 'Out of date' })
  })
  it('blocked on red, yellow, or provisional non-green', () => {
    for (const [s, p] of [['red', 'red'], ['yellow', 'yellow'], ['insufficient_evidence', 'red'], ['insufficient_evidence', 'yellow']] as const)
      expect(gateState({ result: fake(s, p), running: false, runConfigHash: h, currentConfigHash: h }).state).toBe('blocked')
    expect(gateState({ result: fake('red', 'red', 1), running: false, runConfigHash: h, currentConfigHash: h }).body).toMatch(/leaked/)
  })
  it('provisional green is not certified; firm green is certified', () => {
    expect(gateState({ result: fake('insufficient_evidence', 'green'), running: false, runConfigHash: h, currentConfigHash: h })).toMatchObject({ state: 'not_certified', title: 'Not certified yet' })
    expect(gateState({ result: fake('green', 'green'), running: false, runConfigHash: h, currentConfigHash: h })).toMatchObject({ state: 'certified', title: 'Certified' })
  })
})
