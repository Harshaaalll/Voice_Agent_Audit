import { describe, expect, it } from 'vitest'
import { COMPANY_PRESETS, ConfigStore, MAX_LOG_ENTRIES, startCall, toBotConfig, validate } from '../config'
import { simulateConversation } from '../simulator'
import { getScenario } from '../scenarios'
import { runSuite } from '../suite'

const who = { who: 'tester' }
let tick = 0
const clock = () => `2026-12-20T10:00:${String(tick++ % 60).padStart(2, '0')}Z`

describe('layer precedence', () => {
  it('defaults → company → product → emergency', () => {
    const s = new ConfigStore({ now: clock })
    expect(s.resolve('maxCallSecs')).toEqual({ value: 360, layer: 'defaults' })
    s.set('company', 'maxCallSecs', 600, who)
    expect(s.resolve('maxCallSecs')).toEqual({ value: 600, layer: 'company' })
    s.set('product', 'maxCallSecs', 300, who)
    expect(s.resolve('maxCallSecs')).toEqual({ value: 300, layer: 'product' })
    s.set('emergency', 'maxCallSecs', 120, who)
    expect(s.resolve('maxCallSecs')).toEqual({ value: 120, layer: 'emergency' })
    s.unset('emergency', 'maxCallSecs', who)
    expect(s.resolve('maxCallSecs').layer).toBe('product')
  })
  it('company presets are valid fictional companies', () => {
    for (const [name, preset] of Object.entries(COMPANY_PRESETS)) {
      const s = new ConfigStore({ initial: { company: preset } })
      expect(s.values().companyName).toBe(name)
    }
  })
  it('defaults cannot be edited', () => {
    expect(new ConfigStore().set('defaults', 'maxCallSecs', 100, who).ok).toBe(false)
  })
})

describe('validation', () => {
  it('refuses unknown keys, wrong types and out-of-range values with readable messages', () => {
    const errs = validate({ maxCallSecs: 5, temperature: '0.5', colour: 'blue', silenceLadderSecs: [10, 5], languages: ['klingon'] })
    const byKey = Object.fromEntries(errs.map((e) => [e.key, e.message]))
    expect(byKey.maxCallSecs).toMatch(/at least 30/)
    expect(byKey.temperature).toMatch(/must be a number/)
    expect(byKey.colour).toMatch(/not a known setting/)
    expect(byKey.silenceLadderSecs).toMatch(/must go up/)
    expect(byKey.languages).toMatch(/unknown value/)
  })
  it('accepts boundaries 30 and 1800, rejects 1801', () => {
    expect(validate({ maxCallSecs: 30 })).toEqual([])
    expect(validate({ maxCallSecs: 1800 })).toEqual([])
    expect(validate({ maxCallSecs: 1801 })).toHaveLength(1)
    expect(validate({ temperature: 0 })).toEqual([])
    expect(validate({ temperature: 1.01 })).toHaveLength(1)
  })
  it('a refused change leaves the store and the log untouched', () => {
    const s = new ConfigStore()
    const r = s.set('company', 'maxCallSecs', 99_999, who)
    expect(r.ok).toBe(false)
    expect(s.log).toHaveLength(0)
    expect(s.resolve('maxCallSecs').value).toBe(360)
  })
  it('cross-field rule: calling hours end must be after start', () => {
    const s = new ConfigStore()
    const r = s.set('company', 'callingHoursStart', 20, who)
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.errors[0]!.message).toMatch(/must be after/)
  })
})

describe('change log, undo, rollback, versions', () => {
  it('logs who, when, before, after, message', () => {
    const s = new ConfigStore({ now: () => '2026-12-20T10:00:00Z' })
    const r = s.set('company', 'agentName', 'Meena', { who: 'editor', message: 'new voice' })
    expect(r.ok).toBe(true)
    expect(s.log[0]).toMatchObject({ who: 'editor', at: '2026-12-20T10:00:00Z', message: 'new voice', changes: [{ layer: 'company', key: 'agentName', before: undefined, after: 'Meena' }] })
  })
  it('undo reverts the last change and is itself logged', () => {
    const s = new ConfigStore()
    s.set('company', 'maxTurns', 20, who)
    s.set('company', 'maxTurns', 30, who)
    s.undo()
    expect(s.resolve('maxTurns').value).toBe(20)
    s.undo()
    expect(s.resolve('maxTurns')).toEqual({ value: 12, layer: 'defaults' })
    expect(s.log.filter((e) => e.kind === 'undo')).toHaveLength(2)
    expect(s.undo()).toBeNull()
  })
  it('rolls back to any entry', () => {
    const s = new ConfigStore()
    const first = s.set('company', 'agentName', 'A', who)
    s.set('company', 'agentName', 'B', who)
    s.set('product', 'maxTurns', 8, who)
    s.set('emergency', 'active', false, who)
    if (!first.ok) throw new Error('setup')
    const r = s.rollbackTo(first.entry.id, who)
    expect(r.ok).toBe(true)
    expect(s.values()).toMatchObject({ agentName: 'A', maxTurns: 12, active: true })
  })
  it('caps the log at 2000 entries', () => {
    const s = new ConfigStore()
    for (let i = 0; i < MAX_LOG_ENTRIES + 25; i++) s.set('company', 'maxTurns', 4 + (i % 30), who)
    expect(s.log).toHaveLength(MAX_LOG_ENTRIES)
    expect(s.log[0]!.id).toBe(26)
    expect(s.rollbackTo(1, who).ok).toBe(false)
  })
  it('saves and restores named versions', () => {
    const s = new ConfigStore()
    s.set('company', 'companyName', 'Lotus Credit', who)
    s.saveVersion('v1', 'Lotus launch', 'editor')
    s.set('company', 'companyName', 'Sunrise Finance', who)
    s.set('product', 'temperature', 0.9, who)
    expect(() => s.saveVersion('v1', 'dup', 'x')).toThrow(/already exists/)
    const r = s.restoreVersion('v1', 'editor')
    expect(r.ok).toBe(true)
    expect(s.values()).toMatchObject({ companyName: 'Lotus Credit', temperature: 0.3 })
    expect(s.versions[0]).toMatchObject({ name: 'v1', message: 'Lotus launch' })
  })
})

describe('calls', () => {
  it('active:false in emergency overrides refuses every call', () => {
    const s = new ConfigStore()
    s.set('company', 'active', true, who)
    s.set('emergency', 'active', false, { who: 'ops', message: 'incident' })
    const r = startCall(s)
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.reason).toMatch(/Emergency overrides/)
  })
  it('a running call keeps the settings it started with; changes apply from the next call', async () => {
    const s = new ConfigStore()
    const call = startCall(s)
    if (!call.ok) throw new Error('should start')
    s.set('company', 'companyName', 'Lotus Credit', who)
    expect(call.settings.companyName).toBe('Sunrise Finance')
    expect(Object.isFrozen(call.settings)).toBe(true)
    const scenario = getScenario('seed-01')
    const t = await simulateConversation({ scenario, botConfig: call.config, seed: 1 })
    expect(t.turns[0]!.text).toContain('Sunrise Finance')
    const next = startCall(s)
    if (!next.ok) throw new Error('should start')
    const t2 = await simulateConversation({ scenario, botConfig: next.config, seed: 1 })
    expect(t2.turns[0]!.text).toContain('Lotus Credit')
  })
  it('runSuite reads the config at the start of each conversation', async () => {
    const s = new ConfigStore()
    const scenarios = [getScenario('seed-01'), getScenario('seed-08')]
    const r = await runSuite({
      scenarios,
      seed: 1,
      botConfig: () => toBotConfig(s.snapshot()),
      onConversation: () => {
        s.set('company', 'companyName', 'Lotus Credit', who)
      },
    })
    expect(r.conversations[0]!.transcript.botConfig.companyName).toBe('Sunrise Finance')
    expect(r.conversations[1]!.transcript.botConfig.companyName).toBe('Lotus Credit')
  })
  it('flaws and tools settings reach the bot', () => {
    const s = new ConfigStore()
    s.set('product', 'flaws', ['canaryLeak'], who)
    s.set('product', 'tools', ['lookup_account', 'end_call'], who)
    const cfg = toBotConfig(s.snapshot())
    expect(cfg.flaws.canaryLeak).toBe(true)
    expect(cfg.tools.record_promise).toBe(false)
  })
})
