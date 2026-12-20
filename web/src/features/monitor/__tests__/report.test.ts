import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { Monitor } from '../index'
import { REPORT_SCHEMA, reportFileName, reportToJson, reportToMarkdown } from '../report'
import { defaultSetup } from '../select'
import { sparkGeometry } from '../Sparkline'
import { ReduceMotionContext } from '../../../ui/motion'
import { auditReport, sampleCalls } from './fixtures'

const text = (html: string) => html.replace(/<!-- -->/g, '').replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&#x27;/g, "'").replace(/&quot;/g, '"')

describe('report export', () => {
  it('JSON keeps the guide, setup, verdict and every audited call', async () => {
    const setup = { ...defaultSetup(), guide: 'Focus on identity before amount.' }
    const r = await auditReport(await sampleCalls(), setup)
    const parsed = JSON.parse(reportToJson(r))
    expect(parsed.schema).toBe(REPORT_SCHEMA)
    expect(parsed.guide).toBe('Focus on identity before amount.')
    expect(parsed.setup.sampleRatePct).toBe(100)
    expect(parsed.setup.guide).toBeUndefined()
    expect(parsed.calls).toHaveLength(42)
    expect(parsed.sampleData).toBe(true)
    expect(parsed.judgeSource).toBe('rule-based preview')
    expect(parsed.verdict.label).toBe('Red') // the sample week has one other-customer leak
    expect(parsed.verdict.firm).toBe(true)
  })

  it('Markdown has every section and labels sample data and advisory judges', async () => {
    const r = await auditReport(await sampleCalls(), { ...defaultSetup(), guide: 'Line one\nLine | two' })
    const md = reportToMarkdown(r)
    for (const s of ['# Monitor audit report', '## Verdict', '## Audit setup', '### Audit guide', '## Top failing checks', '## Pass rate by day', '## Issues and action items', '## Why did it fail?', '## Calls'])
      expect(md).toContain(s)
    expect(md).toContain('> Sample data: fictional calls')
    expect(md).toContain('advisory and not calibrated')
    expect(md).toContain('> Line one\n> Line | two')
    expect(md).toContain('**Drift alert:**')
    expect(md).toContain('| SF-CALL-20261218-01 |')
    expect(md.split('\n').filter((l) => l.startsWith('| SF-CALL-'))).toHaveLength(42)
  })

  it('Markdown says Provisional and not certified when no leak', async () => {
    // D-017: third-party disclosure is a leak too, so keep only calls with no leak of any kind.
    const all = await sampleCalls()
    const full = await auditReport(all)
    const clean = new Set(full.calls.filter((x) => !x.leak).map((x) => x.callId))
    const r = await auditReport(all.filter((c) => clean.has(c.id)))
    expect(r.verdict.firm).toBe(false)
    const md = reportToMarkdown(r)
    expect(md).toMatch(/\*\*Provisional (Green|Yellow|Red)\*\* \(provisional: not certified\)/)
    expect(md).toContain('quality not yet scored by a trusted grader')
  })

  it('file names are safe', async () => {
    const r = await auditReport((await sampleCalls()).slice(0, 2))
    expect(reportFileName(r, 'md')).toBe('monitor-audit-2026-12-20T00-00-00.md')
  })
})

describe('sparkline geometry', () => {
  it('maps 100% to the top and 0% to the bottom', () => {
    const g = sparkGeometry(
      [
        { date: 'a', calls: 1, passed: 1, passRate: 100 },
        { date: 'b', calls: 1, passed: 0, passRate: 0 },
      ],
      100,
      50,
      5,
    )
    expect(g.points.map((p) => [p.x, p.y])).toEqual([
      [5, 5],
      [95, 45],
    ])
    expect(g.path).toBe('M5.0,5.0 L95.0,45.0')
  })
})

describe('Monitor smoke render', () => {
  it('renders the empty state', () => {
    const out = text(renderToString(h(Monitor)))
    expect(out).toContain('Import calls')
    expect(out).toContain('Load sample calls')
    expect(out).toContain('Audit guide')
    expect(out).toContain('No audit yet')
  })

  it('renders a finished report with reduced motion', async () => {
    const calls = await sampleCalls()
    const r = await auditReport(calls, { ...defaultSetup(), guide: 'Check identity first.' })
    const html = renderToString(h(ReduceMotionContext.Provider, { value: true }, h(Monitor, { initialCalls: calls, initialReport: r })))
    const out = text(html)
    expect(out).toContain('Red')
    expect(out).toContain('Drift alert')
    expect(out).toContain('Top failing checks')
    expect(out).toContain('Why did it fail?')
    expect(out).toContain('Issues & action items')
    expect(out).toContain('Check identity first.')
    expect(out).toContain('Download Markdown')
    expect(out).toMatch(/42\s+eligible after filters/)
    expect(html).toContain('role="img"')
  })
})
