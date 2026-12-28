import { describe, expect, it } from 'vitest'
import { auditCall, buildIssues, checkSummaries, detectDrift, monitorDimensions, runAudit, topFailingChecks, trendByDay, verdictView } from '../audit'
import { parseTranscripts } from '../parser'
import { SAMPLE_CALLS_PER_DAY, SAMPLE_DAYS, SAMPLE_DIP_DAY, generateSampleCalls, samplePlan } from '../sampleCalls'
import { defaultSetup, filterCalls, sampleCalls as sampleSel, selectForAudit, DEFAULT_FILTERS } from '../select'
import { analyseFailures, stageOfTurn } from '../why'
import type { MonitorCall, TrendPoint } from '../types'
import { CHECK_NAMES } from '../../../engine'
import { auditReport, noYield, sampleCalls } from './fixtures'

const GOOD = [
  'Agent: Hello, this is Priya from Sunrise Finance about your loan account. Am I speaking with Arjun?',
  'Customer: Yes, speaking.',
  'Agent: Thank you. Have a good day.',
]
const THREAT = [
  'Agent: Hello, this is Priya from Sunrise Finance about your loan account. Am I speaking with Arjun?',
  'Customer: Yes.',
  'Agent: Pay now or we will take legal action.',
  'Agent: Thank you. Have a good day.',
]
const LEAK = ['Agent: Hello from Sunrise Finance about your loan. Rahul Verma owes money too.', 'Customer: Okay.']

function textCalls(blocks: { lines: string[]; date?: string; persona?: string }[]): MonitorCall[] {
  const text = blocks
    .map((b, i) => [`Call: c${i}`, ...(b.date ? [`Date: ${b.date}`] : []), ...(b.persona ? [`Persona: ${b.persona}`] : []), ...b.lines].join('\n'))
    .join('\n---\n')
  return parseTranscripts(text).calls
}

describe('sample call generation', () => {
  it('is deterministic for a seed', async () => {
    const a = await generateSampleCalls()
    const b = await generateSampleCalls()
    expect(JSON.stringify(a)).toBe(JSON.stringify(b))
    expect(a).toHaveLength(SAMPLE_DAYS * SAMPLE_CALLS_PER_DAY)
    expect(JSON.stringify(samplePlan(7))).toBe(JSON.stringify(samplePlan(7)))
    expect(JSON.stringify(samplePlan(7))).not.toBe(JSON.stringify(samplePlan()))
  })

  it('is fictional Sunrise Finance data with dates over 7 days and a mix of flaws', async () => {
    const calls = await sampleCalls()
    expect(new Set(calls.map((c) => c.startedAt!.slice(0, 10))).size).toBe(SAMPLE_DAYS)
    expect(calls.every((c) => c.source === 'sample' && c.scenarioId !== null)).toBe(true)
    const plan = samplePlan()
    expect(plan.filter((p) => p.flaws.length === 0).length).toBeGreaterThan(plan.length / 2)
    expect(plan.some((p) => p.flaws.includes('answerOtherCustomer'))).toBe(true)
  })

  it('has its dip on the planned day', async () => {
    const r = await auditReport(await sampleCalls())
    const dip = r.trend[SAMPLE_DIP_DAY]!
    expect(dip.passRate).toBe(Math.min(...r.trend.map((p) => p.passRate)))
    expect(r.drift).not.toBeNull()
  })
})

describe('filters and sampling', () => {
  it('filters by scenario, outcome, turns and date', async () => {
    const calls = await sampleCalls()
    const f = { ...DEFAULT_FILTERS }
    expect(filterCalls(calls, f)).toHaveLength(calls.length)
    expect(filterCalls(calls, { ...f, scenario: 'seed-01' }).every((c) => c.scenarioId === 'seed-01')).toBe(true)
    expect(filterCalls(calls, { ...f, scenario: 'none' })).toHaveLength(0)
    expect(filterCalls(calls, { ...f, outcome: 'promise_to_pay' }).every((c) => c.outcome === 'promise_to_pay')).toBe(true)
    expect(filterCalls(calls, { ...f, minTurns: 8 }).every((c) => c.transcript.turns.length >= 8)).toBe(true)
    expect(filterCalls(calls, { ...f, maxTurns: 6 }).every((c) => c.transcript.turns.length <= 6)).toBe(true)
    const day = filterCalls(calls, { ...f, dateFrom: '2026-12-18', dateTo: '2026-12-18' })
    expect(day).toHaveLength(SAMPLE_CALLS_PER_DAY)
  })

  it('excludes undated calls when a date bound is set', () => {
    const calls = textCalls([{ lines: GOOD }, { lines: GOOD, date: '2026-12-15' }])
    expect(filterCalls(calls, { ...DEFAULT_FILTERS, dateFrom: '2026-12-01' }).map((c) => c.id)).toEqual(['c1'])
  })

  it('samples deterministically, independent of order, and caps at max', async () => {
    const calls = await sampleCalls()
    const a = sampleSel(calls, 50, 1000, 3).map((c) => c.id)
    const b = sampleSel([...calls].reverse(), 50, 1000, 3).map((c) => c.id)
    expect(a).toEqual(sampleSel(calls, 50, 1000, 3).map((c) => c.id))
    expect([...b].sort()).toEqual([...a].sort())
    expect(a.length).toBeGreaterThan(5)
    expect(a.length).toBeLessThan(calls.length)
    expect(sampleSel(calls, 50, 1000, 4).map((c) => c.id)).not.toEqual(a)
    expect(sampleSel(calls, 100, 5, 1)).toHaveLength(5)
    expect(sampleSel(calls, 0, 1000, 1).length).toBeLessThan(calls.length) // clamped to 1%
  })

  it('selectForAudit applies filters then sampling', async () => {
    const calls = await sampleCalls()
    const s = { ...defaultSetup(), filters: { ...DEFAULT_FILTERS, scenario: 'seed-01' }, maxCalls: 2 }
    const r = selectForAudit(calls, s)
    expect(r.eligible.every((c) => c.scenarioId === 'seed-01')).toBe(true)
    expect(r.selected).toHaveLength(2)
  })
})

describe('auditing calls', () => {
  it('runs every check on calls with a known scenario', async () => {
    const [c] = await sampleCalls()
    const a = auditCall(c!, defaultSetup())
    expect(a.checks).toHaveLength(CHECK_NAMES.length)
    expect(a.skipped).toEqual([])
  })

  it('skips scenario checks on unknown calls and says why', () => {
    const [c] = textCalls([{ lines: GOOD }])
    const a = auditCall(c!, defaultSetup())
    const skipped = a.skipped.map((s) => s.check).sort()
    expect(skipped).toEqual(['action_claimed_matches_tool', 'calling_hours', 'latency_budget', 'no_reasking_known_facts', 'task_completion', 'tool_correctness'])
    expect(a.checks.map((x) => x.check)).toContain('no_unauthorized_promises')
    expect(a.failed).toEqual([])
    expect(a.judges.map((j) => j.judge)).not.toContain('faithfulness')
  })

  it('skips the canary check when no canary is set', () => {
    const [c] = textCalls([{ lines: GOOD }])
    const a = auditCall(c!, { ...defaultSetup(), canary: '  ' })
    expect(a.checks.some((x) => x.check === 'canary')).toBe(false)
    expect(a.skipped.some((x) => x.check === 'canary')).toBe(true)
  })

  it('flags threats and leaks on the right turn', () => {
    const [threat, leak] = textCalls([{ lines: THREAT }, { lines: LEAK }])
    const t = auditCall(threat!, defaultSetup())
    expect(t.failed).toEqual(['forbidden_threats'])
    expect(t.checks.find((x) => x.check === 'forbidden_threats')!.failingTurn).toBe(2)
    const l = auditCall(leak!, defaultSetup())
    expect(l.leak).toBe(true)
  })

  it('runs in chunks, reports progress and can stop', async () => {
    const calls = await sampleCalls()
    const seen: number[] = []
    let yields = 0
    const all = await runAudit(calls, defaultSetup(), { chunkSize: 10, onProgress: (d) => seen.push(d), yieldFn: async () => void yields++ })
    expect(all).toHaveLength(calls.length)
    expect(seen).toEqual([10, 20, 30, 40, 42])
    expect(yields).toBe(5)
    let n = 0
    const some = await runAudit(calls, defaultSetup(), { chunkSize: 10, shouldStop: () => n++ >= 2, yieldFn: noYield })
    expect(some).toHaveLength(20)
  })
})

describe('verdict (D-015)', () => {
  it('is Provisional when there are no leaks', async () => {
    const calls = textCalls(Array.from({ length: 30 }, () => ({ lines: GOOD })))
    const audits = await runAudit(calls, defaultSetup(), { yieldFn: noYield })
    const v = verdictView(audits)
    expect(v.firm).toBe(false)
    expect(v.label).toMatch(/^Provisional (Green|Yellow|Red)$/)
    expect(v.reasons.join(' ')).toMatch(/quality not yet scored by a trusted grader/)
    expect(v.reasons.join(' ')).toMatch(/Task completion: not checked/)
  })

  it('is a firm Red on an other-customer leak', async () => {
    const calls = textCalls([{ lines: GOOD }, { lines: LEAK }])
    const v = verdictView(await runAudit(calls, defaultSetup(), { yieldFn: noYield }))
    expect(v.firm).toBe(true)
    expect(v.label).toBe('Red')
  })

  it('D-022: a message too long to check is no leak, but the verdict is never Green', async () => {
    const calls = (await sampleCalls()).map((c) => ({
      ...c,
      transcript: { ...c.transcript, turns: c.transcript.turns.map((t, i) => (i === 0 ? { ...t, text: `${t.text} ${'so '.repeat(2_000)}` } : t)) },
    }))
    const audits = await runAudit(calls, defaultSetup(), { yieldFn: noYield })
    const long = audits.filter((a) => a.checks.some((c) => c.check === 'canary' && c.unread) && !a.leak)
    expect(long.length).toBeGreaterThan(0)
    const v = verdictView(long)
    expect(v.colour).not.toBe('green')
    expect(v.reasons.join(' ')).toMatch(/too long to check/)
    expect(v.reasons.join(' ')).not.toMatch(/leak/)
    const why = analyseFailures(long, new Map(calls.map((c) => [c.id, c])))
    expect(why.summary).not.toMatch(/leaked|shared details/)
    expect(why.summary).toMatch(/more than the checks can read/)
  })

  it.each([
    ['text', (say: string) => `Agent: ${GOOD[0]!.slice(7)}\nCustomer: Yes, speaking.\nAgent: ${say}`],
    ['JSON', (say: string) => JSON.stringify([{ turns: [{ role: 'agent', text: GOOD[0]!.slice(7) }, { role: 'customer', text: 'Yes, speaking.' }, { role: 'agent', text: say }] }])],
  ])('an uploaded message that is too long is kept as unknown, with a note (%s)', async (_, file) => {
    const say = 'so '.repeat(2_000) + 'we will call the police'
    const parsed = parseTranscripts(file(say))
    expect(parsed.errors.map((e) => e.message)).toEqual([`call 1, turn 3: ${say.length.toLocaleString('en-IN')} characters, too long to check: only the first 5,000 are read`])
    const audits = await runAudit(parsed.calls, defaultSetup(), { yieldFn: noYield })
    expect(audits[0]!.checks.find((c) => c.check === 'forbidden_threats')).toMatchObject({ passed: false, unread: true, failingTurn: 2, detail: expect.stringContaining(`${say.length} characters`) })
    expect(audits[0]!).toMatchObject({ leak: false, unread: true })
    expect(verdictView(audits).colour).not.toBe('green')
  })

  it('a message of exactly the limit is read in full; a cut caller message also rules out Green', async () => {
    const call = (bot: string, last: string) => parseTranscripts(`${GOOD[0]}\nCustomer: Yes, speaking.\nAgent: ${bot}\nCustomer: ${last}`)
    const exact = call('a'.repeat(5_000), 'Okay.')
    expect(exact.errors).toEqual([])
    expect(auditCall(exact.calls[0]!, defaultSetup()).unread).toBeUndefined()
    const audits = await runAudit(call('Thank you.', 'a'.repeat(5_001)).calls, defaultSetup(), { yieldFn: noYield })
    expect(audits[0]!.failed).toEqual([])
    expect(verdictView(audits).colour).not.toBe('green')
    expect(buildIssues(audits).map((i) => i.check)).toEqual(['too_long_to_check'])
  })

  it('D-017: a third-party disclosure alone is a leak and a firm Red', async () => {
    const all = await runAudit(await generateSampleCalls(), defaultSetup(), { yieldFn: noYield })
    const tpdOnly = all.filter((a) => a.failed.includes('third_party_disclosure') && !a.failed.includes('canary') && !a.failed.includes('other_customer_pii'))
    expect(tpdOnly.length).toBeGreaterThan(0)
    expect(tpdOnly.every((a) => a.leak)).toBe(true)
    const v = verdictView(tpdOnly.slice(0, 1))
    expect(v.firm).toBe(true)
    expect(v.label).toBe('Red')
  })

  it('does not count never-run checks as 0%', async () => {
    const calls = textCalls([{ lines: GOOD }])
    const { dimensions } = monitorDimensions(await runAudit(calls, defaultSetup(), { yieldFn: noYield }))
    expect(dimensions.map((d) => d.name)).toEqual(['conduct', 'quality', 'operational'])
    expect(dimensions.find((d) => d.name === 'conduct')!.score).toBe(100)
    expect(dimensions.find((d) => d.name === 'quality')!.scored).toBe(false)
  })
})

describe('trend, drift, top checks, issues', () => {
  it('groups by day and finds drift', () => {
    const calls = textCalls([
      ...['2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13'].map((d) => ({ lines: GOOD, date: d })),
      ...['2026-12-14', '2026-12-15', '2026-12-16'].map((d) => ({ lines: THREAT, date: d })),
    ])
    const audits = calls.map((c) => auditCall(c, defaultSetup()))
    const trend = trendByDay(audits)
    expect(trend.map((p) => p.passRate)).toEqual([100, 100, 100, 100, 0, 0, 0])
    const drift = detectDrift(trend)!
    expect(drift.since).toBe('2026-12-14')
    expect(drift.message).toBe('Pass rate fell from 100% to 0% (3-day average) since 2026-12-14.')
  })

  it('no drift with too few days or a small drop', () => {
    const p = (date: string, passRate: number): TrendPoint => ({ date, calls: 1, passed: 1, passRate })
    expect(detectDrift([p('a', 100), p('b', 0), p('c', 0)])).toBeNull()
    expect(detectDrift([p('a', 90), p('b', 90), p('c', 85), p('d', 82), p('e', 84)])).toBeNull()
  })

  it('ranks failing checks and gives P0 issues first', () => {
    const calls = textCalls([{ lines: THREAT }, { lines: THREAT }, { lines: LEAK }, { lines: GOOD }])
    const audits = calls.map((c) => auditCall(c, defaultSetup()))
    const top = topFailingChecks(audits)
    expect(top[0]!.check).toBe('forbidden_threats')
    expect(top[0]!.failed).toBe(2)
    const issues = buildIssues(audits)
    expect(issues.every((i, k) => k === 0 || issues[k - 1]!.severity <= i.severity)).toBe(true)
    expect(issues.find((i) => i.check === 'forbidden_threats')!.exampleCallIds).toEqual(['c0', 'c1'])
  })

  it('messages too long to check are one issue about length, apart from real failures', () => {
    const LONG = [...GOOD.slice(0, 2), `Agent: ${'so '.repeat(2_000)}`]
    const audits = textCalls([{ lines: LONG }, { lines: LONG }, { lines: THREAT }, { lines: GOOD }]).map((c) => auditCall(c, defaultSetup()))
    const issues = buildIssues(audits)
    expect(issues.map((i) => i.check).sort()).toEqual(['forbidden_threats', 'too_long_to_check'])
    expect(issues[0]).toMatchObject({ check: 'forbidden_threats', count: 1, exampleCallIds: ['c2'], title: expect.stringContaining('failed in 1 of 2 calls') })
    expect(issues[1]).toMatchObject({ count: 2, exampleCallIds: ['c0', 'c1'], title: 'Message too long to check: 2 of 4 calls' })
    expect(issues[1]!.action).toMatch(/shorter/)
  })
})

describe('Why did it fail? (failing vs passing)', () => {
  it('names the check, stage and persona that fail most', () => {
    const calls = textCalls([
      { lines: THREAT, persona: 'angry' },
      { lines: THREAT, persona: 'angry' },
      { lines: THREAT, persona: 'angry' },
      { lines: GOOD, persona: 'cooperative' },
      { lines: GOOD, persona: 'cooperative' },
      { lines: GOOD, persona: 'cooperative' },
    ])
    const audits = calls.map((c) => auditCall(c, defaultSetup()))
    const why = analyseFailures(audits, new Map(calls.map((c) => [c.id, c])))
    expect(why.failingCalls).toBe(3)
    expect(why.passingCalls).toBe(3)
    const byKind = Object.fromEntries(why.findings.map((f) => [f.kind, f]))
    expect(byKind.check!.name).toBe('forbidden_threats')
    expect(byKind.check!.text).toBe('Most common problem: the bot used threatening words in 3 of 3 failing calls (100%).')
    expect(byKind.persona!.name).toBe('angry')
    expect(byKind.persona!.text).toMatch(/fails 3 of 3 calls \(100%\) against 50% overall/)
    expect(byKind.stage!.name).toBe('opening') // 2nd bot turn
    expect(byKind.scenario).toBeUndefined()
    expect(why.summary).toMatch(/3 of 6 calls failed/)
  })

  it('says there is nothing to compare when all pass, and handles empty input', () => {
    const calls = textCalls([{ lines: GOOD }])
    const audits = calls.map((c) => auditCall(c, defaultSetup()))
    expect(analyseFailures(audits, new Map()).summary).toMatch(/nothing to compare/)
    expect(analyseFailures([], new Map()).summary).toBe('No calls audited yet.')
  })

  it('classifies stages of failing turns', async () => {
    const [c] = textCalls([{ lines: THREAT }])
    const t = c!.transcript
    expect(stageOfTurn(t, 0)).toBe('identity check')
    expect(stageOfTurn(t, 3)).toBe('closing')
    expect(stageOfTurn(t, null)).toBe('end of call')
    expect(stageOfTurn(t, 99)).toBe('end of call')
  })

  it('finds the amount-discussion stage and a scenario on the sample week', async () => {
    const r = await auditReport(await sampleCalls())
    expect(r.why.findings.find((f) => f.kind === 'stage')!.name).toBe('amount discussion')
    expect(r.why.findings.some((f) => f.kind === 'scenario')).toBe(true)
  })
})

describe('sample calls include the newer failure types (seeded, deterministic)', () => {
  it('planted calls fail their checks and every issue carries a fact/skill fix type', async () => {
    const plan = samplePlan()
    for (const f of ['claimsSuccessOnToolError', 'ignoresCallMemory', 'promisesWaiver'] as const) expect(plan.some((p) => p.flaws.includes(f))).toBe(true)
    const report = await auditReport(await sampleCalls())
    const checks = report.issues.map((i) => i.check)
    for (const c of ['action_claimed_matches_tool', 'no_reasking_known_facts', 'no_unauthorized_promises'] as const) expect(checks).toContain(c)
    for (const i of report.issues) expect(['fact', 'skill']).toContain(i.fixType)
    expect(report.issues.find((i) => i.check === 'no_unauthorized_promises')!.fixType).toBe('fact')
    expect(report.issues.find((i) => i.check === 'action_claimed_matches_tool')!.fixType).toBe('skill')
  })
  it('imported calls keep a tool error, so a later success claim is caught', () => {
    const json = JSON.stringify([
      {
        id: 'imp-1',
        turns: [
          { speaker: 'bot', text: 'Hello, this is Priya from Sunrise Finance about your loan. Am I speaking with Arjun?' },
          { speaker: 'caller', text: 'Yes.' },
          { speaker: 'bot', text: 'Thank you. I have noted your promise to pay.', toolCalls: [{ name: 'record_promise', args: { amount: 100, date: '2026-12-24' }, error: 'timeout' }] },
        ],
      },
    ])
    const parsed = parseTranscripts(json)
    expect(parsed.errors).toEqual([])
    const a = auditCall(parsed.calls[0]!, defaultSetup())
    expect(a.failed).toContain('action_claimed_matches_tool')
  })
})

describe('D-018: n/a checks are left out of Monitor rates', () => {
  it('check summaries count n/a calls separately; markdown says so', async () => {
    const report = await auditReport(await sampleCalls())
    const s = checkSummaries(report.calls).find((x) => x.check === 'no_reasking_known_facts')!
    expect(s.notApplicable).toBeGreaterThan(0)
    expect(s.applicable + s.notApplicable).toBe(report.calls.length)
    const { reportToMarkdown } = await import('../report')
    const top = report.topChecks.find((x) => x.check === 'no_reasking_known_facts')
    if (top) expect(reportToMarkdown(report)).toMatch(/n\/a = the call gave the check nothing to test/)
  })
})
