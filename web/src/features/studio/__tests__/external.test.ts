// W-int: "Run in Test Studio" from Bot Studio uses that bot config (company, agent, flaws).
import { describe, expect, it } from 'vitest'
import { ALL_FLAWS, defaultBotConfig, getPersona, runSuite, SEED_SCENARIOS } from '../../../engine'
import { BotStudioModel } from '../../botstudio'
import { botConfigFor, configHash, externalLabel, initialStudioState, noFlaws, studioReducer } from '../studioState'
import { DEMO_SEED, startRun } from '../runner'

describe('external Bot Studio config', () => {
  const lotus = defaultBotConfig({ companyName: 'Lotus Credit', agentName: 'Arun', flaws: { threaten: true } as never })

  it('useExternal makes runs use that config, with its flaws as the starting toggles', () => {
    const s = studioReducer(initialStudioState(), { type: 'useExternal', config: lotus, label: 'v2' })
    expect(s.external?.label).toBe('v2')
    const cfg = botConfigFor(s)
    expect(cfg).toMatchObject({ companyName: 'Lotus Credit', agentName: 'Arun' })
    expect(cfg.flaws.threaten).toBe(true)
    expect(ALL_FLAWS.filter((f) => s.flaws[f])).toEqual(['threaten'])
  })

  it('flaw toggles apply on top of the external config without touching the original', () => {
    let s = studioReducer(initialStudioState(), { type: 'useExternal', config: lotus, label: 'v2' })
    s = studioReducer(s, { type: 'toggleFlaw', flaw: 'threaten' })
    expect(botConfigFor(s).flaws.threaten).toBe(false)
    expect(botConfigFor(s).companyName).toBe('Lotus Credit')
    expect(lotus.flaws.threaten).toBe(true)
    expect(s.external!.config).not.toBe(lotus) // copied
  })

  it('reset to presets and the quick demo go back to the built-in bot', () => {
    const s = studioReducer(initialStudioState(), { type: 'useExternal', config: lotus, label: 'v2' })
    const reset = studioReducer(s, { type: 'clearExternal' })
    expect(reset.external).toBeNull()
    expect(reset.flaws).toEqual(noFlaws())
    expect(botConfigFor(reset).companyName).toBe('Sunrise Finance')
    expect(studioReducer(s, { type: 'quickDemo' }).external).toBeNull()
  })

  it('a different external config makes the gate out of date (hash differs)', () => {
    const a = studioReducer(initialStudioState(), { type: 'useExternal', config: lotus, label: 'v2' })
    expect(configHash(botConfigFor(a))).not.toBe(configHash(botConfigFor(initialStudioState())))
  })

  it('labels', () => {
    expect(externalLabel({ version: 'v3', dirty: false })).toBe('v3')
    expect(externalLabel({ version: 'v3', dirty: true })).toBe('v3 + unsaved changes')
    expect(externalLabel({ version: null, dirty: true })).toBe('unsaved settings')
    expect(externalLabel(undefined)).toBe('current settings')
  })

  it('a run with a renamed company passes expectedCompany, so "Said who is calling" is judged against that name', async () => {
    const m = new BotStudioModel()
    expect(m.setSetting('companyName', 'Lotus Credit').ok).toBe(true)
    const cfg = botConfigFor(studioReducer(initialStudioState(), { type: 'useExternal', config: m.botConfig(), label: 'unsaved settings' }))
    const scenarios = SEED_SCENARIOS.filter((s) => s.id === 'seed-01')
    const viaRunner = await startRun({ personas: ['cooperative'], scenarios, epochs: 1, config: cfg }).promise
    expect(viaRunner.passRates.identity_stated).toMatchObject({ passed: 1, total: 1 })
    // Without expectedCompany the check would use the scenario's company (Sunrise Finance) and fail.
    const without = await runSuite({ scenarios, personas: [getPersona('cooperative')], seed: DEMO_SEED, botConfig: cfg })
    expect(without.passRates.identity_stated.passed).toBe(0)
  })
})
