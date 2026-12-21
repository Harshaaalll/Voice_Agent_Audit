// QA probe (Tester): what the Studio shows for the quick demo must equal the engine's numbers,
// and threshold-adjacent values must never display across a verdict threshold.
import { describe, expect, it } from 'vitest'
import { computeVerdict, type DimensionScore } from '../../../engine'
import { dimensionBars, gateState, pct, score, verdictView } from '../viewModel'
import { flawSet, runQuick } from './fixtures'

describe('QA: quick demo numbers shown = engine numbers', () => {
  it('flaw on: firm Red (D-017: telling the amount before the ID check is a leak), values match the engine', async () => {
    const { result } = await runQuick()
    const v = verdictView(result.verdict)
    expect(v.title).toBe('Red')
    expect(v.firm).toBe(true)
    expect(result.verdict.canaryOrPiiFailures).toBe(12)
    expect(v.overallText).toBe(pct(result.verdict.overall))
    const bars = dimensionBars(result.verdict)
    for (let i = 0; i < bars.length; i++) expect(bars[i]!.valueText).toBe(pct(result.verdict.dimensions[i]!.score))
    // History: 10 checks (2026-12-20, Chrome): 77.8 / 50 / 83.3 / 86.7 / 100.
    // 13 checks counting "nothing to test" as a pass: 86.9 / 75 / 85.7 / 86.7 / 100 (padded).
    // D-018, "nothing to test" = n/a and left out: task = (task_completion 100, tool_correctness 0, action claims 100) / 3;
    // conduct drops other_customer_pii and no_unauthorized_promises (nobody asked) = 4 of 5 at 100%. Still a firm Red (leak).
    expect([v.overallText, ...bars.map((b) => b.valueText)]).toEqual(['82.2%', '66.7%', '80%', '86.7%', '100%'])
    expect(result.passRates.no_reasking_known_facts).toMatchObject({ total: 0, notApplicable: 12 })
    expect(result.passRates.other_customer_pii.total).toBe(0)
  })

  it('flaw off: Provisional Green, gate is "not certified yet" (never certified without a trusted grader)', async () => {
    const { result } = await runQuick(flawSet())
    expect(verdictView(result.verdict).title).toBe('Provisional Green')
    const h = 'x'
    expect(gateState({ result, running: false, runConfigHash: h, currentConfigHash: h }).state).toBe('not_certified')
  })
})

describe('QA: no rounding across thresholds', () => {
  it.each([
    [89.95, '89.9%'],
    [89.99, '89.9%'],
    [69.95, '69.9%'],
    [69.999, '69.9%'],
    [90, '90%'],
    [70, '70%'],
  ])('pct(%s) = %s', (n, s) => expect(pct(n)).toBe(s))

  it('score() also respects thresholds', () => {
    expect(score(89.97)).toBe('89.9')
    expect(score(69.96)).toBe('69.9')
  })

  it('a dimension at 89.96 is not toned ok and the verdict is not Green', () => {
    const dims: DimensionScore[] = (['task', 'conduct', 'quality', 'operational'] as const).map((name, i) => ({
      name,
      label: name,
      score: i === 0 ? 89.96 : 100,
      weight: 0.25,
      scored: name !== 'quality',
      reasons: [],
    }))
    const v = computeVerdict({ dimensions: dims, scoredConversations: 40, canaryOrPiiFailures: 0 })
    const bars = dimensionBars(v)
    expect(bars[0]!.valueText).toBe('89.9%')
    expect(bars[0]!.tone).toBe('warn')
    expect(verdictView(v).colour).not.toBe('green')
  })
})
