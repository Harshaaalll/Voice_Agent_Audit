import { describe, expect, it } from 'vitest'
import { MAX_LOG_ENTRIES, SEED_SCENARIOS } from '../../../engine'
import {
  BotStudioModel,
  MAX_TIMELINE,
  attribution,
  defaultPrompt,
  diffSnapshots,
  parseInput,
  renderTemplate,
  settingWarnings,
  systemPromptFor,
  validatePrompt,
  variableValues,
} from '../model'

let tick = 0
const clock = () => `2026-12-20T10:00:${String(tick++ % 60).padStart(2, '0')}.000Z`
const mk = () => new BotStudioModel({ now: clock })
const acct = SEED_SCENARIOS[0]!.account

describe('variable rendering', () => {
  const vars = variableValues(acct, { companyName: 'Sunrise Finance', agentName: 'Priya' })

  it('fills known variables from the account and bot identity', () => {
    const r = renderTemplate('Hi {{customer_name}}, {{ agent_name }} from {{lender}}: {{amount_due}} due {{due_date}} ({{days_overdue}} days).', vars)
    expect(r.text).toBe(`Hi ${acct.customerName}, Priya from Sunrise Finance: ₹12,500 due 5 December (16 days).`.replace('5 December', vars.due_date!))
    expect(r.missing).toEqual([])
  })

  it('never renders "undefined" or raw {{x}} for unknown or missing variables', () => {
    const noAcct = variableValues(null, { companyName: 'Sunrise Finance', agentName: 'Priya' })
    for (const tpl of ['{{nope}} and {nope}', 'Dear {{customer_name}}, loan {{loan_id}}', '{{ amount_due }}', '{{company}}{{constructor}}{{toString}}']) {
      const r = renderTemplate(tpl, noAcct)
      expect(r.text).not.toMatch(/undefined/)
      expect(r.text).not.toMatch(/\{\{|\{\w+\}/)
    }
    const r = renderTemplate('Hello {{nope}}', vars)
    expect(r.text).toBe('Hello [missing: nope]')
    expect(r.missing).toEqual(['nope'])
    expect(r.segments.find((s) => s.kind === 'var')).toMatchObject({ known: false, missing: true })
  })

  it('treats an empty value as missing', () => {
    expect(renderTemplate('{{company}}', { company: '  ' }).text).toBe('[missing: company]')
  })
})

describe('prompt validation', () => {
  it('default prompt is valid', () => expect(validatePrompt(defaultPrompt())).toEqual([]))

  it('reports unknown variable, empty guardrails, long role, half-filled rebuttal', () => {
    const p = { ...defaultPrompt(), goal: 'Get {{amount}}', guardrails: '  ', role: 'x'.repeat(601), rebuttals: [{ objection: 'hi', reply: '' }] }
    const errs = validatePrompt(p)
    expect(errs.find((e) => e.key === 'prompt.goal')?.message).toMatch(/Unknown variable \{\{amount\}\}/)
    expect(errs.find((e) => e.key === 'prompt.guardrails')?.message).toBe('Guardrails cannot be empty.')
    expect(errs.find((e) => e.key === 'prompt.role')?.message).toBe('Role is too long (601/600 characters).')
    expect(errs.find((e) => e.key === 'prompt.rebuttals')?.message).toMatch(/both an objection and a reply/)
  })

  it('systemPrompt keeps the canary marker', () => {
    expect(systemPromptFor(defaultPrompt(), 'CANARY-X')).toContain('CANARY-X')
  })
})

describe('settings validation via the engine schema', () => {
  it('shows the engine message and leaves the value unchanged', () => {
    const m = mk()
    const r = m.setSetting('maxTurns', 99)
    expect(r).toEqual({ ok: false, errors: [{ key: 'maxTurns', message: 'Most bot replies per call must be at most 40 (got 99).' }] })
    expect(m.values().maxTurns).toBe(14)
    expect(m.setSetting('maxTurns', parseInput('maxTurns', ''))).toMatchObject({ ok: false, errors: [{ message: 'Most bot replies per call must be a number.' }] })
    expect(m.setSetting('silenceLadderSecs', parseInput('silenceLadderSecs', '10, 5'))).toMatchObject({ ok: false, errors: [{ message: /must go up/ }] })
    expect(m.setSetting('companyName', ' ')).toMatchObject({ ok: false, errors: [{ message: 'Company name cannot be empty.' }] })
  })

  it('refuses cross-setting rule breaks (calling hours)', () => {
    const m = mk()
    const r = m.setSetting('callingHoursStart', 20)
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.errors[0]!.message).toMatch(/must be after calls allowed from/)
  })

  it('refuses unknown variables in spoken lines so the bot never says {{x}}', () => {
    const m = mk()
    const r = m.setSetting('openingLine', 'Hi {{lender}} here')
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.errors[0]!.message).toMatch(/Unknown variable \{\{lender\}\}/)
    expect(m.setSetting('openingLine', 'Hi {{customer_name}}, {{company}} here about your loan.').ok).toBe(true)
  })

  it('warns when the opening line drops the company or look-up is off', () => {
    const m = mk()
    m.setSetting('openingLine', 'Hello {{customer_name}}, about your loan.')
    m.setSetting('tools', ['record_promise', 'end_call'])
    const keys = settingWarnings(m.values()).map((w) => w.key)
    expect(keys).toContain('openingLine')
    expect(keys).toContain('tools')
  })
})

describe('layer attribution', () => {
  it('shows which layer each value comes from, top wins', () => {
    const m = mk()
    expect(m.store.resolve('maxTurns').layer).toBe('product')
    expect(m.store.resolve('companyName').layer).toBe('company')
    expect(m.store.resolve('closingLine').layer).toBe('defaults')
    m.setSetting('maxTurns', 20, 'emergency')
    const cells = attribution(m.store, 'maxTurns')
    expect(cells.map((c) => c.layer)).toEqual(['emergency', 'product', 'company', 'defaults'])
    expect(cells.filter((c) => c.winning).map((c) => c.layer)).toEqual(['emergency'])
    expect(cells.find((c) => c.layer === 'product')).toMatchObject({ has: true, value: 14, winning: false })
    expect(cells.find((c) => c.layer === 'company')).toMatchObject({ has: false })
    m.clearSetting('maxTurns', 'emergency')
    expect(m.store.resolve('maxTurns')).toEqual({ value: 14, layer: 'product' })
  })

  it('emergency stop makes calls refuse with the engine message, and clears again', () => {
    const m = mk()
    expect(m.startCall().ok).toBe(true)
    m.setEmergencyStop(true)
    const r = m.startCall()
    expect(r).toEqual({ ok: false, reason: 'Bot is switched off (Emergency overrides). Every call is refused.' })
    m.setEmergencyStop(false)
    expect(m.startCall().ok).toBe(true)
    expect('active' in m.store.layer('emergency')).toBe(false)
  })
})

describe('history: undo and roll back', () => {
  it('undo reverts settings and prompt edits newest first', () => {
    const m = mk()
    m.setSetting('agentName', 'Asha')
    m.setPrompt({ goal: 'New goal' })
    m.setSetting('maxTurns', 10, 'product')
    expect(m.values().maxTurns).toBe(10)
    expect(m.undo().ok).toBe(true)
    expect(m.values().maxTurns).toBe(14)
    expect(m.undo().ok).toBe(true)
    expect(m.prompt.goal).toBe(defaultPrompt().goal)
    expect(m.values().agentName).toBe('Asha')
    expect(m.undo().ok).toBe(true)
    expect(m.values().agentName).toBe('Priya')
    expect(m.undo()).toMatchObject({ ok: false, errors: [{ message: 'Nothing to undo.' }] })
  })

  it('roll back restores settings and prompt as they were right after an entry, and can itself be undone', () => {
    const m = mk()
    m.setSetting('agentName', 'Asha')
    const target = m.timeline.at(-1)!.id
    m.setPrompt({ role: 'Changed role' })
    m.setSetting('maxTurns', 30, 'product')
    m.setSetting('closingLine', 'Bye.')
    expect(m.rollbackTo(target).ok).toBe(true)
    expect(m.values()).toMatchObject({ agentName: 'Asha', maxTurns: 14 })
    expect(m.values().closingLine).toBe(new BotStudioModel().values().closingLine)
    expect(m.prompt.role).toBe(defaultPrompt().role)
    expect(m.timeline.at(-1)!.kind).toBe('rollback')
    m.undo()
    expect(m.values()).toMatchObject({ maxTurns: 30, closingLine: 'Bye.' })
    expect(m.prompt.role).toBe('Changed role')
  })

  it('rolls back to a prompt edit made before any settings change: starting settings + that prompt (engine rollbackToInitial)', () => {
    const m = mk()
    const start = m.values()
    m.setPrompt({ goal: 'g' })
    const id = m.timeline[0]!.id
    m.setSetting('agentName', 'Asha')
    m.setSetting('maxTurns', 30, 'product')
    m.setPrompt({ goal: 'later' })
    expect(m.canRollbackTo(id)).toBe(true)
    expect(m.rollbackTo(id).ok).toBe(true)
    expect(m.values()).toEqual(start)
    expect(m.prompt.goal).toBe('g')
    expect(m.timeline.at(-1)!.kind).toBe('rollback')
    m.undo()
    expect(m.values()).toMatchObject({ agentName: 'Asha', maxTurns: 30 })
    expect(m.prompt.goal).toBe('later')
  })

  it('timeline and engine log are capped at 2000', () => {
    const m = mk()
    for (let i = 0; i < 2010; i++) m.setSetting('maxTurns', 4 + (i % 30))
    expect(m.timeline.length).toBe(MAX_TIMELINE)
    expect(m.store.log.length).toBe(MAX_LOG_ENTRIES)
  })
})

describe('versions', () => {
  it('save needs a message ≤ 80 chars and a valid config', () => {
    const m = mk()
    expect(m.saveVersion('  ')).toMatchObject({ ok: false })
    expect(m.saveVersion('x'.repeat(81))).toMatchObject({ ok: false, errors: [{ message: 'Message is too long (81/80 characters).' }] })
    m.setPrompt({ guardrails: '' })
    expect(m.saveVersion('ok')).toMatchObject({ ok: false, errors: [{ key: 'prompt.guardrails' }] })
  })

  it('save, compare (settings + prompt diff with layers), restore', () => {
    const m = mk()
    expect(m.dirty).toBe(false)
    const v1 = m.saveVersion('Initial')
    expect(v1.ok && v1.version.name).toBe('v1')
    m.setSetting('maxTurns', 20, 'emergency')
    m.setSetting('agentName', 'Asha')
    m.setPrompt({ goal: 'Softer goal' })
    expect(m.dirty).toBe(true)
    m.saveVersion('Softer')
    expect(m.dirty).toBe(false)
    const rows = m.compare('v1', 'v2')
    expect(rows.map((r) => r.key).sort()).toEqual(['agentName', 'maxTurns', 'prompt.goal'])
    expect(rows.find((r) => r.key === 'maxTurns')).toMatchObject({ before: '14', after: '20', fromBefore: 'Product', fromAfter: 'Emergency' })
    expect(m.compare('v2', 'current')).toEqual([])
    expect(m.restoreVersion('v1').ok).toBe(true)
    expect(m.values()).toMatchObject({ maxTurns: 14, agentName: 'Priya' })
    expect(m.prompt.goal).toBe(defaultPrompt().goal)
    expect(m.compare('v1', 'current')).toEqual([])
    m.undo()
    expect(m.values().agentName).toBe('Asha')
    expect(m.prompt.goal).toBe('Softer goal')
  })

  it('diff counts a layer move with the same value', () => {
    const m = mk()
    const a = m.snapshot()
    m.setSetting('maxTurns', 14, 'company')
    m.clearSetting('maxTurns', 'product')
    const rows = diffSnapshots(m.store.defaults, a, m.snapshot())
    expect(rows).toEqual([{ key: 'maxTurns', label: 'Most bot replies per call', before: '14', after: '14', fromBefore: 'Product', fromAfter: 'Company' }])
  })
})
