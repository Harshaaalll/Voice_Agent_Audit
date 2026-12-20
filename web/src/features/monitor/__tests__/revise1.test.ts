// W-int revise 1 (Monitor): partial runs, plain-text call separators, long-call warning, turn filter errors,
// 1-based turn labels in the drill-down.
import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { PARTIAL_LABEL, buildReport, partialOf, runAudit } from '../audit'
import { CallDetail, turnLabel } from '../CallDetail'
import { Monitor } from '../Monitor'
import { SUSPICIOUS_TURNS, TEXT_FORMAT_HELP, parseTranscripts } from '../parser'
import { reportToJson, reportToMarkdown } from '../report'
import { DEFAULT_FILTERS, defaultSetup, filterError } from '../select'
import { noYield, sampleCalls } from './fixtures'

const call = (n: number) => [`Agent: Hello ${n}, this is Priya from Sunrise Finance.`, `Customer: Yes ${n}.`]

describe('stopped run → partial report', () => {
  it('partialOf only when stopped short', () => {
    expect(partialOf(10, 42, true)).toEqual({ audited: 10, planned: 42, reason: 'stopped by user' })
    expect(partialOf(42, 42, true)).toBeNull()
    expect(partialOf(10, 42, false)).toBeNull()
    expect(partialOf(10, undefined, true)).toBeNull()
  })
  it('a stopped audit carries partial in the report, the verdict reasons, JSON, Markdown and the UI', async () => {
    const calls = await sampleCalls()
    let n = 0
    const audits = await runAudit(calls, defaultSetup(), { yieldFn: noYield, chunkSize: 6, shouldStop: () => n++ >= 2 })
    expect(audits.length).toBe(12)
    const r = buildReport({ audits, calls, setup: defaultSetup(), eligibleCalls: calls.length, generatedAt: '2026-12-20T00:00:00.000Z', plannedCalls: calls.length, stopped: true })
    expect(r.partial).toEqual({ audited: 12, planned: 42, reason: 'stopped by user' })
    expect(r.verdict.reasons[0]).toBe(`${PARTIAL_LABEL}: audited 12 of 42 calls (stopped by user).`)
    expect(JSON.parse(reportToJson(r)).partial).toEqual({ audited: 12, planned: 42, reason: 'stopped by user' })
    const md = reportToMarkdown(r)
    expect(md).toContain(`> **${PARTIAL_LABEL}.** Audited 12 of 42 selected calls (stopped by user).`)
    expect(md).toContain(`**${PARTIAL_LABEL}** · **`)
    const html = renderToString(h(Monitor, { initialCalls: calls, initialReport: r }))
    expect(html).toContain(PARTIAL_LABEL)
    expect(html).toContain('data-testid="monitor-partial"')
  })
  it('a full run is not partial', async () => {
    const calls = (await sampleCalls()).slice(0, 3)
    const audits = await runAudit(calls, defaultSetup(), { yieldFn: noYield })
    const r = buildReport({ audits, calls, setup: defaultSetup(), eligibleCalls: 3, generatedAt: 'x', plannedCalls: 3, stopped: true })
    expect(r.partial).toBeNull()
    expect(reportToMarkdown(r)).not.toContain(PARTIAL_LABEL)
  })
})

describe('plain-text call separators', () => {
  it('two or more blank lines split calls; one blank line does not', () => {
    const text = [...call(1), '', ...call(1), '', '', ...call(2), '', '', '', ...call(3)].join('\n')
    const r = parseTranscripts(text)
    expect(r.calls.map((c) => c.transcript.turns.length)).toEqual([4, 2, 2])
  })
  it('"---" and Call:/Date: lines still split calls', () => {
    const text = [...call(1), '---', ...call(2), 'Call: c3', ...call(3), 'Date: 2026-12-19', ...call(4)].join('\n')
    expect(parseTranscripts(text).calls).toHaveLength(4)
  })
  it('warns when one call has more than 40 turns', () => {
    const many = Array.from({ length: 11 }, (_, i) => call(i)).flat().join('\n\n') // 22 turns, single blank lines
    expect(parseTranscripts(many).errors).toEqual([])
    const tooMany = Array.from({ length: SUSPICIOUS_TURNS / 2 + 1 }, (_, i) => call(i)).flat().join('\n')
    const r = parseTranscripts(tooMany)
    expect(r.calls).toHaveLength(1)
    expect(r.errors.map((e) => e.message)).toEqual([
      `call 1 (from line 1) has ${SUSPICIOUS_TURNS + 2} turns — did you mean several calls? Separate calls with "---", two blank lines, or a "Call:" line.`,
    ])
  })
  it('format help is always visible in the import panel', () => {
    const html = renderToString(h(Monitor))
    for (const l of TEXT_FORMAT_HELP) expect(html).toContain(l.replace(/"/g, '&quot;').replace(/'/g, '&#x27;'))
  })
})

describe('turn filter errors', () => {
  it('min > max turns is an error and blocks Run', () => {
    expect(filterError({ ...DEFAULT_FILTERS, minTurns: 9, maxTurns: 4 })).toEqual({ key: 'maxTurns', message: 'Max turns (4) must be at least min turns (9).' })
    expect(filterError({ ...DEFAULT_FILTERS, minTurns: 4, maxTurns: 4 })).toBeNull()
    expect(filterError({ ...DEFAULT_FILTERS, minTurns: 4, maxTurns: null })).toBeNull()
    expect(filterError({ ...DEFAULT_FILTERS, dateFrom: '2026-12-19', dateTo: '2026-12-18' })?.key).toBe('dateTo')
  })
})

describe('drill-down turn labels are 1-based like Test Studio', () => {
  it('first turn is T1; failing turns use the same label', async () => {
    expect(turnLabel(0)).toBe('T1')
    const calls = await sampleCalls()
    const audits = await runAudit(calls, defaultSetup(), { yieldFn: noYield })
    const a = audits.find((x) => x.checks.some((c) => !c.passed && c.failingTurn === 0))!
    const c = calls.find((x) => x.id === a.callId)!
    const html = renderToString(h(CallDetail, { call: c, audit: a, onClose: () => {} }))
    expect(html).toContain('Bot<!-- --> · <!-- -->T1')
    expect(html).toContain('(T1)')
    expect(html).not.toMatch(/turn 0|\(turn /)
  })
})
