// Round 3 (QA item 4): a failed or timed-out tool call is visible, with screen-reader text, in the Test Studio
// player, Bot Studio chat and Monitor call detail.
import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { ToolChip } from '../features/studio/Player'
import { CallDetail } from '../features/monitor/CallDetail'
import { generateSampleCalls, runAudit } from '../features/monitor'
import { defaultSetup } from '../features/monitor/select'
import { toolLabel, toolSrText } from '../ui/toolStatus'

const timedOut = { name: 'record_promise' as const, args: { amount: 9150, date: '2026-12-24' }, result: null, error: 'timeout' }

describe('tool errors are visible', () => {
  it('labels', () => {
    expect(toolLabel(timedOut)).toBe('record_promise ✕ timed out')
    expect(toolLabel({ name: 'lookup_account', error: 'error' })).toBe('lookup_account ✕ failed')
    expect(toolLabel({ name: 'lookup_account' })).toBe('lookup_account')
    expect(toolSrText(timedOut)).toBe('Tool record_promise failed: timed out.')
  })
  it('Test Studio tool chip', () => {
    const html = renderToString(h(ToolChip, { call: timedOut }))
    expect(html).toContain('✕ timed out')
    expect(html).toContain('tool-chip-error')
    expect(html).toContain('Tool record_promise failed: timed out.')
  })
  it('Monitor call detail shows the planted record_promise timeout', async () => {
    const calls = await generateSampleCalls()
    const call = calls.find((c) => c.transcript.turns.some((t) => t.toolCalls.some((x) => x.error === "timeout")))
    expect(call).toBeDefined()
    const [audit] = await runAudit([call!], defaultSetup(), { yieldFn: async () => {} })
    const html = renderToString(h(CallDetail, { call: call!, audit: audit!, onClose: () => {} }))
    expect(html).toMatch(/✕ timed out/)
    expect(html).toContain('failed: timed out.')
  })
})
